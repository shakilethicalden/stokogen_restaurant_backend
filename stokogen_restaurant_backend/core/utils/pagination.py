from rest_framework.pagination import PageNumberPagination
from core.utils.api_response import api_response


class BasePagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 100

    def get_paginated_response(self, data):
        return api_response(
            success=True,
            message="Data retrieved successfully",
            count=self.page.paginator.count,
            total_pages=self.page.paginator.num_pages,
            current_page=self.page.number,
            next=self.get_next_link(),
            previous=self.get_previous_link(),
            data=data,
        )