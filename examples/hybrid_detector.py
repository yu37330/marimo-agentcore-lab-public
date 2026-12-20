"""オフライン評価用のハイブリッド候補。現行の監視カタログには登録しない。"""
try:
    from .detector_catalog import DEFAULT_DETECTOR, scan_detector
    from .cusum_detector import CUSUM_ID
except ImportError:
    from detector_catalog import DEFAULT_DETECTOR, scan_detector
    from cusum_detector import CUSUM_ID

HYBRID_OR = "experimental-hybrid-or-v1"
HYBRID_GATE = "experimental-hybrid-gated-v1"
GATE_PP = 2.5
VALID = {"candidate", "within_rule", "not_evaluable"}

def combine(mad, cusum, policy):
    """一方の検知器が判定不能なら利用可能な検知器に切り替える。"""
    if policy not in (HYBRID_OR, HYBRID_GATE):
        raise ValueError("Unknown hybrid policy")
    if mad["as_of"] != cusum["as_of"] or mad["dimension"] != cusum["dimension"]:
        raise ValueError("Incompatible detector observations")
    m = {r["group"]:r for r in mad["breakdown"]}
    c = {r["group"]:r for r in cusum["breakdown"]}
    findings = []
    for group in sorted(set(m)|set(c)):
        mr, cr = m.get(group,{}), c.get(group,{})
        ms = mr.get("status","not_evaluable")
        cs = cr.get("status","not_evaluable")
        if ms not in VALID or cs not in VALID:
            raise ValueError("Unknown component status")
        mv, cv = ms!="not_evaluable", cs!="not_evaluable"
        route = "both" if mv and cv else "mad_only" if mv else "cusum_only" if cv else "none"
        # CUSUMの過去の累積だけでなく、現在も悪化していることを要求する。
        # 比較には既存検知器の4桁丸め済みdelta_ppを用いる。
        delta = cr.get("delta_pp")
        gate = cs=="candidate" and policy==HYBRID_GATE and (delta is None or delta<GATE_PP)
        mhit = ms=="candidate"
        chit = cs=="candidate" and not gate
        status = "candidate" if mhit or chit else "within_rule" if mv or cv else "not_evaluable"
        if status=="candidate":
            reason = "MADとCUSUM" if mhit and chit else "MAD" if mhit else "CUSUM"
        elif status=="not_evaluable":
            reason = "両手法が判定不能"
        elif gate:
            reason = "当日悪化幅の条件を満たさないためCUSUM候補を抑制"
        else:
            reason = "利用可能なルールに非該当"
        findings.append({"group":group,"status":status,"reason":reason,
            "route":route,"mad_status":ms,"cusum_status":cs,"cusum_delta_pp":delta,
            "cusum_gate_suppressed":gate,"recovery_allowed":route=="both" and status=="within_rule"})
    return {"as_of":mad["as_of"],"dimension":mad["dimension"],"detector_id":policy,
            "breakdown":findings,"synthetic_only":True}

def scan_hybrid(data, dimension, policy=HYBRID_GATE):
    return combine(scan_detector(data,dimension,DEFAULT_DETECTOR),scan_detector(data,dimension,CUSUM_ID),policy)
