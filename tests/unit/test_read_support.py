"""Unknown or unresolved import problems must not silently pass the import gate."""

import pytest

from panelbom.core.read_support import (
    ImportAssessment,
    ImportBlockedError,
    ImportStatus,
    ReadIssue,
)


def test_no_issues_only_passes_the_import_gate():
    assessment = ImportAssessment(())
    assert assessment.status is ImportStatus.NO_KNOWN_BLOCKERS
    assert assessment.require_no_blockers() is None
    assert not assessment.issue_counts


@pytest.mark.parametrize("code", [
    "nested_insert_not_expanded", "block_content_not_read", "minsert_not_expanded",
    "xref_not_read", "paperspace_not_read", "missing_block", "unsupported_entity",
    "invalid_source", "attribute_mtext_not_read", "future_unknown_code",
])
def test_every_unresolved_issue_blocks_supported_processing(code):
    issue = ReadIssue(code, "Evidence not fully extracted", "A1")
    assessment = ImportAssessment((issue,))
    assert assessment.status is ImportStatus.BLOCKED
    with pytest.raises(ImportBlockedError, match=code):
        assessment.require_no_blockers()
    assert issue.action


def test_assessment_is_a_snapshot_and_counts_each_occurrence():
    issue = ReadIssue("minsert_not_expanded", "Array not expanded", "A1")
    incoming = [issue, issue, ReadIssue("future_code", "New issue")]
    assessment = ImportAssessment(incoming)
    incoming.clear()
    assert dict(assessment.issue_counts) == {"minsert_not_expanded": 2, "future_code": 1}
    assert assessment.status is ImportStatus.BLOCKED
    assert "unknown" in assessment.issues[-1].action


@pytest.mark.parametrize("code,message", [("", "Details"), (" ", "Details"), ("code", "")])
def test_blank_issues_are_rejected(code, message):
    with pytest.raises(ValueError):
        ReadIssue(code, message)


@pytest.mark.parametrize("payload", ["", b"", {}, None, False])
def test_invalid_empty_payload_is_not_treated_as_an_issue_free_import(payload):
    with pytest.raises(TypeError):
        ImportAssessment(payload)
