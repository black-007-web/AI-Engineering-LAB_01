
from typing import Any


NO_EVIDENCE_MESSAGE = (
    "I couldn't find sufficient information in the selected document "
    "to answer that question. Try asking about a topic covered in the document."
)


def assess_answer_quality(
    evidence_result: dict[str, Any],
    retrieved_count: int,
) -> dict[str, Any]:

    answer = str(
        evidence_result.get("answer") or ""
    ).strip()

    supported = bool(
        evidence_result.get("supported")
    )

    evidence_score = float(
        evidence_result.get("evidence_score") or 0.0
    )

    # Keep the score within the expected 0–1 range.
    evidence_score = max(0.0, min(1.0, evidence_score))

    if retrieved_count <= 0:
        status = "no_retrieval"
        confidence_level = "none"
        should_abstain = True

    elif not answer or not supported:
        status = "insufficient_evidence"
        confidence_level = "low"
        should_abstain = True

    elif evidence_score >= 0.45:
        status = "supported"
        confidence_level = "high"
        should_abstain = False

    elif evidence_score >= 0.30:
        status = "partially_supported"
        confidence_level = "medium"
        should_abstain = False

    else:
        status = "weakly_supported"
        confidence_level = "low"
        should_abstain = False

    confidence = (
        0.0 if should_abstain else round(evidence_score, 4)
    )

    return {
        "status": status,
        "confidence": confidence,
        "confidence_level": confidence_level,
        "should_abstain": should_abstain,
        "evidence_score": round(evidence_score, 4),
        "answer": (
            NO_EVIDENCE_MESSAGE
            if should_abstain
            else answer
        ),
    }
