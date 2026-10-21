from unittest import mock

from django.test import SimpleTestCase
from drf_spectacular.drainage import GENERATOR_STATS
from drf_spectacular.generators import SchemaGenerator
from drf_spectacular.validation import validate_schema

import users_auth.schema  # noqa: F401  registers the JWT scheme


class OpenAPISchemaTests(SimpleTestCase):
    def test_schema_is_valid_and_complete(self):
        # Run `manage.py spectacular --validate` to see the messages.
        GENERATOR_STATS.reset()
        with mock.patch.object(GENERATOR_STATS, "silent", True):
            schema = SchemaGenerator().get_schema(request=None, public=True)
        validate_schema(schema)
        self.assertEqual(dict(GENERATOR_STATS._error_cache), {}, "Schema generation reported errors.")
        for path in ("/api/orders/{id}/receipt/", "/api/attendance/clock-in/", "/api/shifts/bulk/", "/api/reports/sales/"):
            self.assertIn(path, schema["paths"])
        self.assertIn("jwtAuth", schema["components"]["securitySchemes"])
        receipt_id = schema["paths"]["/api/orders/{id}/receipt/"]["get"]["parameters"][0]
        self.assertEqual(receipt_id["schema"], {"type": "string", "format": "uuid"})
