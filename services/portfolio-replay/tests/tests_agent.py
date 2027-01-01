"""운영 에이전트 시험의 카드 조합 함수를 빌려 쓴다(그 폴더의 tests 패키지를 끌어오지 않게 파일로 읽는다)."""
import importlib.util
from pathlib import Path

_p = Path(__file__).resolve().parents[2] / "dashboard-agent/tests/test_catalog.py"
_s = importlib.util.spec_from_file_location("agent_test_catalog", _p)
_m = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_m)
CAT, combos, filled = _m.CAT, _m.combos, _m.filled
