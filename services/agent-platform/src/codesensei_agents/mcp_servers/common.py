import os
from ..catalog import configured_catalog
from ..domain import BoundTools
from ..store import configured_store


def bound_tools():
    return BoundTools(configured_store(), configured_catalog(),
        os.environ["CODESENSEI_USER_ID"], os.environ["CODESENSEI_ASSESSMENT_ID"],
        os.getenv("CODESENSEI_QUESTION_ID"))
