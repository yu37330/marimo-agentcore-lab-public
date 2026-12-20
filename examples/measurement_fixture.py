"""固定seedの合成例。設備ごとの別々の現象を埋め込む。"""
from datetime import date,timedelta
import random
from examples.measurement_contracts import MeasurementBundle

AS_OF=date(2026,12,19)
EQUIPMENT=["A","B","C","D"]

def make_measurements():
    rng=random.Random(6151)
    quality=[];cycles=[];sensors=[]
    for offset in range(14,-1,-1):
        day=AS_OF-timedelta(days=offset)
        for group in EQUIPMENT:
            n=400+rng.choice((-40,0,40))
            defect=round(n*(0.04+rng.choice((-0.005,0,0.005))))
            if offset==0 and group=="A":
                defect=round(n*0.12)
            quality.append({"day":day,"equipment":group,"inspected":n,"defective":defect})
            for j in range(12):
                duration=round(10+rng.uniform(-1,1)+(4 if offset==0 and group=="B" else 0),4)
                cycles.append({"day":day,"equipment":group,"sample_id":f"c{j}","duration_s":duration})
                # 通常は共通負荷に応じて3センサーが相関する。Cだけ相関を崩す。
                load=rng.uniform(-1,1)
                temp=round(60+4*load+rng.uniform(-0.2,0.2),4)
                vibration=round(3+0.6*load+rng.uniform(-0.03,0.03)+(0.9 if offset==0 and group=="C" else 0),4)
                current=round(20+2*load+rng.uniform(-0.1,0.1),4)
                sensors.append({"day":day,"equipment":group,"sample_id":f"s{j}",
                    "temperature_c":temp,"vibration_mm_s":vibration,"current_a":current})
    return MeasurementBundle(as_of=AS_OF,equipment=EQUIPMENT,quality=quality,cycles=cycles,sensors=sensors)

def fixture_bytes():
    return make_measurements().model_dump_json().encode("utf-8")
