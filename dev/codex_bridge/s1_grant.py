"""Match the independent support selection to its one original operator request."""
from copy import deepcopy
from uuid import UUID
import hashlib
import os

from registration import same

MESSAGE_DIGEST = '29fc082e2ecf4e8274e8d44bdee4c38d759fe866400724b277470f3a690fd4a5'
CALL_DIGEST = '838d7d31569416be583bc7e1b0445c5f41fcc378491f322a98c22e7dd5c42943'
INSTANCE_DIGEST = 'efb03f0c804cab75b9466d8dbd6555c46a72a27128c7110c1abecd327155ccd7'

def original_instance_created():
    """Read a local deployment binding only if it matches the frozen source."""
    stamp = os.environ.get('CHALDEA_ORIGINAL_INSTANCE_CREATED', '')
    if not stamp.isascii() or not stamp.isdecimal() or hashlib.sha256(stamp.encode()).hexdigest() != INSTANCE_DIGEST:
        raise ValueError('original_instance_binding_unavailable')
    return int(stamp)


def require_separate_authorization(reference):
    """Other budget and owner interfaces accept both message and call identifiers."""
    if not isinstance(reference, str):
        return
    for token in reference.strip().split('/'):
        if hashlib.sha256(token.encode()).hexdigest() == CALL_DIGEST:
            raise ValueError('s1_authorization_requires_original_task')
        try:
            message = str(UUID(token))
        except ValueError:
            continue
        if hashlib.sha256(('00/' + message).encode()).hexdigest() == MESSAGE_DIGEST:
            raise ValueError('s1_authorization_requires_original_task')


def validate_s1_grant(source, authorization_ref, expected_file_sha256, device_binding, budget,
                      budget_fields, support_conditions):
    if not isinstance(authorization_ref, str) or hashlib.sha256(authorization_ref.encode()).hexdigest() != MESSAGE_DIGEST:
        raise ValueError('s1_original_message_required')
    if not same(device_binding, dict(instance='1', created_timestamp=original_instance_created())):
        raise ValueError('s1_original_instance_required')
    if not isinstance(budget, dict) or set(budget) != budget_fields:
        raise ValueError('s1_budget_fields_changed')
    for key, value in budget.items():
        if type(value) is not int:
            raise ValueError('s1_integer_budget_required')
        if key == 'max_inputs':
            valid = value == 1
        elif key == 'timeout_ms':
            valid = 0 < value <= 30000
        else:
            valid = value == 0
        if not valid:
            raise ValueError('s1_single_selection_budget_required')
    if source is None:
        raise ValueError('s1_verified_operator_source_required')
    expected = dict(schema='automata-independent-s1-grant-1', authorization_ref=authorization_ref,
                    file_sha256=expected_file_sha256, device_binding=device_binding, budget=budget,
                    action='select_support', stop_at='team', max_frame_age_ms=1500,
                    support_conditions=support_conditions)
    grant = source.verified_grant(authorization_ref)
    if not same(grant, expected):
        raise ValueError('s1_operator_grant_missing_or_changed')
    return deepcopy(grant)
