def is_example_shop(business_id: int) -> bool:
    # Business ids 101-110 are seed shops: delete them before the contest submission.
    return 101 <= business_id <= 110
