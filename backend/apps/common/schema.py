from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import OpenApiTypes
from rest_framework.generics import GenericAPIView
from rest_framework.views import APIView


class StandardApiSchema(AutoSchema):
    def _uses_generic_body(self):
        view = self.view
        return (
            isinstance(view, APIView)
            and not isinstance(view, GenericAPIView)
            and not callable(getattr(view, 'get_serializer', None))
            and not callable(getattr(view, 'get_serializer_class', None))
            and not hasattr(view, 'serializer_class')
        )

    def get_request_serializer(self):
        if self._uses_generic_body():
            return OpenApiTypes.OBJECT
        return super().get_request_serializer()

    def get_response_serializers(self):
        if self._uses_generic_body():
            return OpenApiTypes.OBJECT
        return super().get_response_serializers()

    def get_operation_id(self):
        path = self.path.strip('/').replace('/', '_').replace('{', '').replace('}', '').replace('-', '_')
        return f'{self.method.lower()}_{path}'
