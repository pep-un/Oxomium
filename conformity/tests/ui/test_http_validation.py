from django.db import connections, router
from django.http import Http404
from django.test import SimpleTestCase

from conformity.http_validation import validate_pk
from conformity.models import Conformity, Framework, Organization


class ValidatePKTests(SimpleTestCase):
    def test_integer_and_decimal_string(self):
        for model in (Organization, Framework, Conformity):
            for value in (1, "1", "001"):
                with self.subTest(model=model, value=value):
                    self.assertEqual(validate_pk(value, model), 1)

    def test_invalid_format(self):
        for value in (None, "", True, False, 1.0, "1.0", " 1", "+1", "1_0", "１２", 0, -1):
            with self.subTest(value=value):
                with self.assertRaises(Http404):
                    validate_pk(value, Conformity)

    def test_backend_primary_key_bounds(self):
        for model in (Organization, Framework, Conformity):
            connection = connections[router.db_for_read(model)]
            _, upper = connection.ops.integer_field_range(model._meta.pk.get_internal_type())
            if upper is not None:
                with self.subTest(model=model):
                    self.assertEqual(validate_pk(upper, model), upper)
                    with self.assertRaises(Http404):
                        validate_pk(upper + 1, model)
