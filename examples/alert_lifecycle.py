"""日次の検知判定とアラート状態を分離する純粋状態遷移。通知は送信しない。"""
from dataclasses import dataclass
from datetime import date, timedelta

RECOVERY_DAYS = 2

@dataclass(frozen=True)
class AlertState:
    last_day: str | None = None
    episode_seq: int = 0
    active_episode: int | None = None
    clear_streak: int = 0

def advance(state: AlertState, day: str, status: str, *, recovery_allowed: bool=True):
    """欠測や一部検知器の判定不能は復旧の証拠にしない。"""
    current=date.fromisoformat(day)
    if current.isoformat()!=day:
        raise ValueError("Use ISO observation date")
    if state.last_day and current!=date.fromisoformat(state.last_day)+timedelta(days=1):
        raise ValueError("Replay exactly one calendar day at a time; fill gaps as not_evaluable")
    if status not in ("candidate","within_rule","not_evaluable"):
        raise ValueError("Unknown detector status")
    seq=state.episode_seq
    active=state.active_episode
    streak=state.clear_streak
    event_episode=active
    if status=="candidate":
        streak=0
        if active is None:
            seq+=1
            active=event_episode=seq
            event="opened"
        else:
            event="ongoing"
    elif status=="not_evaluable" or not recovery_allowed:
        # 中断で連続性が切れる。開いている事象を自動的に閉じない。
        streak=0
        event="unknown_open" if active is not None else "unknown_closed"
    elif active is None:
        streak=0
        event="inactive"
    else:
        streak+=1
        if streak>=RECOVERY_DAYS:
            event="recovered"
            active=None
            streak=0
        else:
            event="recovery_pending"
    next_state=AlertState(day,seq,active,streak)
    return next_state,{"event":event,"episode_id":event_episode,"active":active is not None,
        "clear_streak":streak,"notification_candidate":event=="opened"}
