"""Has a policy changed since its rules were reviewed? (Task 35, warn only.)

Each criteria file records the `policy_version` it was reviewed against; the registry records the
document's current version (from `data/sources.md`). They are compared after collapsing
whitespace, with no other normalisation, so a real wording change is never missed.
"""


def same_policy_version(reviewed: str, registry: str) -> bool:
    return " ".join(reviewed.split()) == " ".join(registry.split())


def version_changed_note(reviewed: str, registry: str) -> str:
    return (
        "the policy has changed since its rules were reviewed"
        f" (reviewed: {reviewed}; now: {registry})"
    )
