from ..assets import ASSET_GEN_CAP
from ..jobs.spec import RETRY_CAP

__all__ = ["ASSET_GEN_CAP", "RETRY_CAP", "policy_note"]


def policy_note() -> str:
    return f"재시도 상한 {RETRY_CAP}회 · 에셋 생성 {ASSET_GEN_CAP}회 · 관리자가 올릴 수 없음."


