from pathlib import Path

from itirf import load_domain_pack


ROOT = Path(__file__).resolve().parents[1]
TEST_INSURANCE_PACK = load_domain_pack(ROOT / "domains" / "insurance")