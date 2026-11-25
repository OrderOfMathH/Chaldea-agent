"""Owner selection shared by the CLI and editor owner bootstrap.

Both clients validate frozen scope independently before calling
select_owner(). This module performs no I/O and has no dependency on
docs or test files.
"""

SCOPE_SCHEMA = "automata-task-owner-launch-scope-1"
RECOVERY_SCOPE_SCHEMA = "automata-task-owner-launch-scope-2"
SUPERVISED_PERMISSION = "supervised_t1_local"


def select_owner(permission, binding, default_command, special_id,
                 special_sha, resolve_special):
    """Return the (cwd, argv) command that should own the validated plan.

    Ordinary plans, and any plan outside supervised mode, keep the original
    default command unchanged. Only the exact special plan ID with the exact
    frozen file SHA in supervised mode is routed to the trusted
    resolve_special() callback, which owns all installation/registration
    enforcement. Its refusal propagates and its command is returned as-is.
    """
    if permission != SUPERVISED_PERMISSION or binding["plan_id"] != special_id:
        return default_command
    if binding.get("file_sha256") != special_sha:
        raise ValueError("alice_frozen_file_sha_mismatch")
    return resolve_special()
