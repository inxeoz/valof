from app.schemas import RequestModel


class FraudCaseOpenRequest(RequestModel):
    assignee_user_id: str | None = None


class ReviewFlagAssignmentRequest(RequestModel):
    assignee_user_id: str
