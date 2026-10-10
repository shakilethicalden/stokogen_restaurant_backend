from rest_framework.response import Response
from rest_framework import status


def api_response(
    *,
    success=True,
    message="",
    count=None,
    total_pages=None,
    current_page=None,
    next=None,
    previous=None,
    data=None,
    status_code=status.HTTP_200_OK
):
    response = {
        "success": success,
        "message": message,
    }
    
    if count is not None:
        response.update({
            "count": count,
            "total_pages": total_pages,
            "current_page": current_page,
            "next": next,
            "previous": previous,
        })

    response["data"] = data if data is not None else []

    return Response(response, status=status_code)
