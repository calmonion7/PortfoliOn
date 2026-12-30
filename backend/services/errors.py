from fastapi import HTTPException


def not_found(ticker: str, context: str = "") -> HTTPException:
    where = {"holdings": "보유종목", "watchlist": "관심종목"}.get(context, "목록")
    detail = f"{where}에 없는 종목입니다. ({ticker})"
    return HTTPException(status_code=404, detail=detail)


def already_exists(ticker: str, context: str = "") -> HTTPException:
    what = "이미 보유한 종목입니다." if context == "holdings" else "이미 담은 종목입니다."
    detail = f"{what} ({ticker})"
    return HTTPException(status_code=400, detail=detail)
