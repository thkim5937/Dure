from app.domain.ai import ContentDraft, IdeaDraft


class FakeAIProvider:
    """Deterministic Korean sample text. Inputs are ignored: nothing is sent, stored or logged."""

    def generate_request_message(
        self, sender, receiver, collaboration_types, *, timeout_s: float = 7.0
    ) -> str:
        return "안녕하세요! 가까운 가게끼리 함께 이벤트를 해보면 좋을 것 같아 연락드려요."

    def generate_ideas(
        self, sender, receiver, collaboration_types, message, *, timeout_s: float = 7.0
    ) -> list[IdeaDraft]:
        return [
            IdeaDraft("아침 빵과 커피 세트", "빵과 음료를 묶어 할인된 가격에 판매해요.", "두 가게 모두 아침 방문객이 늘어요."),
            IdeaDraft("주말 팝업 코너", "주말 하루씩 서로의 가게에 코너를 열어요.", "서로의 단골에게 가게를 알릴 수 있어요."),
            IdeaDraft("스탬프 카드 교환", "두 가게에서 모을 수 있는 스탬프 카드를 만들어요.", "두 가게 모두 재방문이 늘어요."),
        ]

    def generate_content(
        self, idea: IdeaDraft, sender, receiver, format: str, *, timeout_s: float = 7.0
    ) -> ContentDraft:
        return ContentDraft(
            "빵과 커피가 만났어요",
            "갓 구운 빵과 천천히 내린 커피, 두 가게가 함께 준비한 특별한 하루를 만나보세요.",
            ("#NOOK", "#함께해요"),
        )
