import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients import Base, Db
from gsrs.converters import ConversionError, Converter


class Upper(Converter):
    """A converter that upper-cases the payload it is handed."""

    def __init__(self):
        self.calls = []

    def from_target(self, payload):
        self.calls.append(payload)
        return {"converted": str(payload).upper()}

    def to_target(self, payload):
        return str(payload).lower()


class MinimalClient(Base):
    """Concrete :class:`Base` implementing the abstract contract."""

    def close(self) -> None:
        return None

    def get(self, id, version=None):
        return None

    def edits(self, id):
        return []

    def search(self, query=None):
        return []

    def iterate(self, query=None):
        if False:
            yield None

    def save(self, obj):
        return obj

    def validate(self, obj):
        return {"valid": True, "payload": obj}

    def approve(self, id):
        return None


class TypedModel:
    """Stand-in for a ``gsrs.model`` class."""

    @classmethod
    def _resource_path(cls):
        return "substances"

    @classmethod
    def _id_field(cls):
        return "uuid"

    @classmethod
    def model_validate(cls, payload):
        return (cls, payload)


class UntypedModel:
    """A model class without the ``gsrs.model`` path/id hooks."""


class BaseContractTests(unittest.TestCase):
    def test_base_is_abstract(self):
        with self.assertRaises(TypeError):
            Base()

    def test_base_cannot_be_instantiated_with_a_resource_type(self):
        # ``Base`` declares abstract methods, so passing a resource type does
        # not make it instantiable.
        with self.assertRaises(TypeError):
            Base(resource_type=TypedModel)

    def test_raw_mode_leaves_resource_type_unset(self):
        client = MinimalClient()

        self.assertIsNone(client.resource_type)
        self.assertIsNone(client.id_field)

        payload = {"a": 1}
        self.assertIs(client._cast_payload(payload), payload)

    def test_resource_type_derives_the_id_field(self):
        client = MinimalClient(resource_type=TypedModel)

        self.assertIs(client.resource_type, TypedModel)
        self.assertEqual(client.id_field, "uuid")
        self.assertEqual(
            client._cast_payload({"a": 1}),
            (TypedModel, {"a": 1}),
        )

    def test_resource_type_without_hooks_leaves_id_field_unset(self):
        client = MinimalClient(resource_type=UntypedModel)

        self.assertIs(client.resource_type, UntypedModel)
        self.assertIsNone(client.id_field)

    def test_base_has_no__resource_path(self):
        # The entity segment is only meaningful to a client that builds URLs,
        # so it lives on ``Http`` rather than in the shared contract.
        self.assertFalse(hasattr(MinimalClient(), "_resource_path"))

    def test_explicit_id_field_wins(self):
        client = MinimalClient(
            resource_type=TypedModel,
            id_field="id",
        )

        self.assertEqual(client.id_field, "id")

    def test_cast_payload_returns_none_unchanged(self):
        client = MinimalClient(resource_type=TypedModel)

        self.assertIsNone(client._cast_payload(None))

    def test_converter_defaults_to_none(self):
        self.assertIsNone(MinimalClient().converter)

    def test_cast_payload_passes_the_payload_through_without_a_converter(self):
        client = MinimalClient()

        payload = {"cml": "<cml/>"}

        self.assertIs(client._cast_payload(payload), payload)

    def test_cast_payload_validates_the_payload_without_a_converter(self):
        client = MinimalClient(resource_type=TypedModel)

        payload = {"cml": "<cml/>"}

        self.assertEqual(client._cast_payload(payload)[1], payload)

    def test_cast_payload_does_not_run_the_converter(self):
        converter = Upper()
        client = MinimalClient(resource_type=TypedModel, converter=converter)

        client._cast_payload("benzene")

        # Conversion belongs to the call site, so ``_cast_payload`` is cast-only.
        self.assertEqual(converter.calls, [])

    def test_cast_payload_casts_what_the_converter_returned(self):
        converter = Upper()
        client = MinimalClient(resource_type=TypedModel, converter=converter)

        resource_type, payload = client._cast_payload(client._convert_from("benzene"))

        self.assertIs(resource_type, TypedModel)
        self.assertEqual(payload, {"converted": "BENZENE"})
        self.assertEqual(converter.calls, ["benzene"])

    def test_converter_only_ever_receives_the_payload(self):
        converter = Upper()
        client = MinimalClient(resource_type=TypedModel, converter=converter)

        client._convert_from({"a": 1})

        self.assertEqual(converter.calls, [{"a": 1}])

    def test_cast_payload_rejects_extra_arguments(self):
        client = MinimalClient(resource_type=TypedModel, converter=Upper())

        with self.assertRaises(TypeError):
            client._cast_payload("benzene", name="benzene")

    def test_convert_from_returns_the_converted_dict_without_a_resource_type(self):
        client = MinimalClient(converter=Upper())

        self.assertEqual(client._convert_from("benzene"), {"converted": "BENZENE"})

    def test_cast_payload_does_not_convert_none(self):
        converter = Upper()
        client = MinimalClient(resource_type=TypedModel, converter=converter)

        self.assertIsNone(client._cast_payload(None))
        self.assertEqual(converter.calls, [])

    def test_convert_from_is_the_identity_without_a_converter(self):
        client = MinimalClient()

        payload = {"cml": "<cml/>"}

        self.assertIs(client._convert_from(payload), payload)

    def test_convert_from_runs_from_target(self):
        converter = Upper()
        client = MinimalClient(converter=converter)

        self.assertEqual(client._convert_from("benzene"), {"converted": "BENZENE"})
        self.assertEqual(converter.calls, ["benzene"])

    def test_convert_to_is_the_identity_without_a_converter(self):
        client = MinimalClient()

        payload = {"substanceClass": "chemical"}

        self.assertIs(client._convert_to(payload), payload)

    def test_convert_to_runs_to_target(self):
        client = MinimalClient(converter=Upper())

        self.assertEqual(client._convert_to("BENZENE"), "benzene")

    def test_rejects_a_converter_that_is_not_a_converter(self):
        with self.assertRaises(TypeError):
            MinimalClient(converter="cml")

    def test_conversion_error_propagates(self):
        class Broken(Converter):
            def from_target(self, payload):
                raise ConversionError("nope")

            def to_target(self, payload):
                return payload

        client = MinimalClient(resource_type=TypedModel, converter=Broken())

        with self.assertRaises(ConversionError):
            client._cast_payload(client._convert_from("benzene"))

    def test_db_stub_close_is_idempotent(self):
        client = Db(resource_type=TypedModel)

        client.close()
        client.close()

        self.assertTrue(client._closed)

    def test_db_stub_methods_exist(self):
        client = Db(resource_type=TypedModel)

        with self.assertRaises(NotImplementedError):
            client.get("abc")
        with self.assertRaises(NotImplementedError):
            client.edits("abc")
        with self.assertRaises(NotImplementedError):
            client.search("name:aspirin")
        with self.assertRaises(NotImplementedError):
            next(client.iterate())
        with self.assertRaises(NotImplementedError):
            client.save({"resourceType": "Substance"})
        with self.assertRaises(NotImplementedError):
            client.validate({"resourceType": "Substance"})
        with self.assertRaises(NotImplementedError):
            client.approve("abc")


if __name__ == "__main__":
    unittest.main()
