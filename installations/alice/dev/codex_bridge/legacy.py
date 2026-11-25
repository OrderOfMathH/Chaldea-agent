"""Reuse the existing Automata pure models; never import a device controller."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUTOMATA = ROOT / 'dev/fgo_automata'
sys.path.insert(0, str(AUTOMATA))
from script_input import digest
from turn_plan import validate, missing_fields, retry_for_turn
from execution_handoff import build_request
from execution_contract import build_contract
from card_rules import match_groups, evaluate_result, RetryCursor
from support_policy import freeze_support, select_support

PLAN = AUTOMATA / 'plans/alice-max-t1-test-1.0.json'
FILE_SHA256 = 'd78d065d224f5e471be220a6a82ef05586fab8a840c9cf80461e35b2b4fc3b38'
