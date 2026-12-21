"""Tests for the ``Http`` URL split.

The last segment of ``base_url`` is taken as the entity segment a client
addresses, and ``base_url`` keeps everything before it. A client that builds its
own URLs overrides both after construction, which is what ``Opsin`` and ``Fhir``
do.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from gsrs.clients.http import Http


class MinimalHttp(Http):
    """Concrete :class:`Http` with the abstract operations stubbed out."""

    def get(self, id, version=None):
        return None

    def edits(self, id):
        return []

    def search(self, query=None):
        return []

    def iterate(self, query=None):
        return iter(())

    def save(self, obj):
        return obj

    def validate(self, obj):
        return None

    def approve(self, id):
        return None


class Model:
    """Stand-in for a ``gsrs.model`` class that names its collection."""

    @classmethod
    def _resource_path(cls):
        return "substances"


def client(base_url="https://example.test/api/v1", **kwargs):
    return MinimalHttp(base_url, **kwargs)


class UrlSplitTests(unittest.TestCase):
    def test_takes_the_last_base_url_segment_as_the_collection(self):
        self.assertEqual(client()._resource_path, "v1")

    def test_strips_that_segment_from_base_url(self):
        # Otherwise the collection would be addressed twice, as
        # ``/api/v1/v1``.
        self.assertEqual(client().base_url, "https://example.test/api")

    def test_collection_url_round_trips_to_the_url_as_supplied(self):
        subject = client()
        self.assertEqual(
            subject._resource_url(),
            "https://example.test/api/v1",
        )
        self.assertEqual(
            subject._resource_url("abc"),
            "https://example.test/api/v1/abc",
        )

    def test_a_trailing_slash_is_not_a_segment(self):
        subject = client("https://example.test/api/v1/")

        self.assertEqual(subject.base_url, "https://example.test/api")
        self.assertEqual(subject._resource_path, "v1")

    def test_a_multi_segment_base_url_keeps_all_but_the_last_segment(self):
        subject = client("https://example.test/api/v1/substances")

        self.assertEqual(subject.base_url, "https://example.test/api/v1")
        self.assertEqual(subject._resource_path, "substances")

    def test_the_model_hook_is_not_consulted(self):
        # The split reads the URL only, so a model that names its collection
        # does not change which segment is addressed.
        subject = client(resource_type=Model)

        self.assertEqual(subject._resource_path, "v1")

    def test_a_bare_host_splits_into_a_scheme_and_a_host_segment(self):
        # ``rsplit`` always yields two parts, so a URL with no path puts its
        # host in ``_resource_path``.
        subject = client("https://example.test")

        self.assertEqual(subject.base_url, "https:/")
        self.assertEqual(subject._resource_path, "example.test")


class RelativePathTests(unittest.TestCase):
    def test_relative_paths_resolve_against_base_url(self):
        # ``whoami`` and a next-page link resolve against ``base_url``, which is
        # the URL with the collection segment removed.
        subject = client()

        self.assertEqual(
            subject._build_url("whoami"),
            "https://example.test/api/whoami",
        )

    def test_absolute_paths_are_left_alone(self):
        subject = client()

        self.assertEqual(
            subject._build_url("https://other.test/api/v1/substances"),
            "https://other.test/api/v1/substances",
        )


if __name__ == "__main__":
    unittest.main()
