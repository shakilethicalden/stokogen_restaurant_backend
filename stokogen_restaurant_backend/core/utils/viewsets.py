from django.db.models.deletion import ProtectedError
from rest_framework import serializers, status, viewsets
from core.utils.api_response import api_response


class BaseModelViewSet(viewsets.ModelViewSet):

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        return response  # pagination already formats response

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        return api_response(
            success=True,
            message="Data retrieved successfully",
            data=response.data
        )

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        return api_response(
            success=True,
            message="Created successfully",
            data=response.data,
            status_code=status.HTTP_201_CREATED
        )

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        return api_response(
            success=True,
            message="Updated successfully",
            data=response.data
        )

    def destroy(self, request, *args, **kwargs):
        try:
            super().destroy(request, *args, **kwargs)
        except ProtectedError:
            raise serializers.ValidationError({
                "detail": "This record has related history and cannot be deleted. Deactivate it instead."
            })
        return api_response(
            success=True,
            message="Deleted successfully",
            data=[]
        )

class BaseReadOnlyViewSet(viewsets.ReadOnlyModelViewSet):
    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        return response  # pagination already formats response

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        return api_response(
            success=True,
            message="Data retrieved successfully",
            data=response.data
        )
