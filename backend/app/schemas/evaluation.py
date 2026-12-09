from datetime import datetime
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class EvaluationWeights(BaseModel):
    """Configurable criterion weights for Phase D chunking quality evaluation."""

    sentence_integrity: float = Field(default=0.20, ge=0.0, le=1.0)
    paragraph_integrity: float = Field(default=0.15, ge=0.0, le=1.0)
    semantic_coherence: float = Field(default=0.15, ge=0.0, le=1.0)
    context_preservation: float = Field(default=0.15, ge=0.0, le=1.0)
    chunk_size_consistency: float = Field(default=0.15, ge=0.0, le=1.0)
    content_coverage: float = Field(default=0.10, ge=0.0, le=1.0)
    duplication_control: float = Field(default=0.10, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _ensure_nonzero_total(self) -> "EvaluationWeights":
        total = (
            self.sentence_integrity
            + self.paragraph_integrity
            + self.semantic_coherence
            + self.context_preservation
            + self.chunk_size_consistency
            + self.content_coverage
            + self.duplication_control
        )
        if total <= 0.0:
            raise ValueError("Evaluation weights must sum to a value greater than 0.")
        return self

    def normalized_dict(self) -> Dict[str, float]:
        raw = {
            "sentence_integrity": self.sentence_integrity,
            "paragraph_integrity": self.paragraph_integrity,
            "semantic_coherence": self.semantic_coherence,
            "context_preservation": self.context_preservation,
            "chunk_size_consistency": self.chunk_size_consistency,
            "content_coverage": self.content_coverage,
            "duplication_control": self.duplication_control,
        }
        total = sum(raw.values())
        return {k: v / total for k, v in raw.items()}


class CriterionScore(BaseModel):
    """Transparent breakdown for one measurable or heuristic evaluation criterion."""

    name: str
    label: str
    score: Optional[float] = None
    weight: float
    effective_weight: float
    weighted_contribution: float
    metric_type: Literal["measurable", "heuristic"]
    available: bool = True
    details: str


class MethodEvaluationResult(BaseModel):
    """Structured Phase D quality evaluation result for a single chunking method."""

    document_id: str
    method_name: str
    method_label: str
    overall_quality_score: float
    individual_criterion_scores: Dict[str, CriterionScore] = Field(default_factory=dict)
    total_chunks: int
    average_chunk_size: float
    minimum_chunk_size: int
    maximum_chunk_size: int
    sentence_boundary_violations: int
    paragraph_boundary_violations: int
    duplication_rate: float
    intentional_overlap_rate: float
    content_coverage: float
    unavailable_criteria: List[str] = Field(default_factory=list)
    evaluation_explanation: str
    strengths: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)


class ChunkingRecommendation(BaseModel):
    """Document-specific best-method recommendation derived from actual scores."""

    status: Literal["recommended", "close_tie", "insufficient_evidence"]
    recommended_method: Optional[str] = None
    recommended_method_label: Optional[str] = None
    recommended_score: Optional[float] = None
    runner_up_method: Optional[str] = None
    runner_up_method_label: Optional[str] = None
    runner_up_score: Optional[float] = None
    score_margin: float = 0.0
    close_tie_detected: bool = False
    reason: str
    strengths: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    evidence_note: str


class DocumentChunkingEvaluationResponse(BaseModel):
    """Complete Phase D evaluation across all 8 chunking methods for a document."""

    document_id: str
    document_name: str
    total_pages: int
    evaluated_at: datetime
    chunks_fingerprint: str
    weights: EvaluationWeights
    recommendation: ChunkingRecommendation
    methods: List[MethodEvaluationResult] = Field(default_factory=list)


class ChunkRelevanceRating(BaseModel):
    """Relevance judgment (0-5) assigned to one retrieved chunk for a question."""

    rank: int
    chunk_id: str
    page: int
    similarity_score: float
    relevance_rating: Optional[int] = Field(default=None, ge=0, le=5)
    rationale: Optional[str] = None


class QuestionRelevanceResult(BaseModel):
    """Aggregated relevance evaluation for one question under one chunking method."""

    question: str
    evaluated_chunks: int
    valid_ratings_count: int
    sum_ratings: Optional[int] = None
    max_possible_ratings: int
    relevance_score_pct: Optional[float] = None
    status: Literal["evaluated", "failed", "no_chunks"]
    error_message: Optional[str] = None
    chunk_ratings: List[ChunkRelevanceRating] = Field(default_factory=list)


class MethodRelevanceResult(BaseModel):
    """Context Relevance Score (%) and breakdown for one chunking method across all questions."""

    method_name: str
    method_label: str
    total_chunks: int
    average_chunk_size: float
    overall_quality_score: float
    sum_ratings: Optional[int] = None
    max_possible_ratings: int
    valid_questions_count: int
    total_questions_count: int
    context_relevance_score_pct: Optional[float] = None
    status: Literal["evaluated", "partial", "failed"]
    error_message: Optional[str] = None
    question_results: List[QuestionRelevanceResult] = Field(default_factory=list)


class RelevanceEvaluationRequest(BaseModel):
    """Request parameters for evaluating 8-method retrieval relevance on a document."""

    questions: Optional[List[str]] = None
    top_k: int = Field(default=3, ge=1, le=10)
    refresh: bool = False


class DocumentRelevanceEvaluationResponse(BaseModel):
    """Comparison matrix of Context Relevance Score (%) across all 8 chunking methods."""

    document_id: str
    document_name: str
    evaluated_at: Optional[datetime] = None
    top_k: int
    questions: List[str] = Field(default_factory=list)
    overall_average_relevance_pct: Optional[float] = None
    best_method_by_relevance: Optional[str] = None
    best_method_label: Optional[str] = None
    best_relevance_score_pct: Optional[float] = None
    status: Literal["completed", "partial", "failed", "not_evaluated"]
    warning: Optional[str] = None
    methods: List[MethodRelevanceResult] = Field(default_factory=list)
