"""Tests for :class:`gsrs.responses.EditInfo`."""

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pydantic import ValidationError

from gsrs.responses import EditInfo

CREATED = datetime(2024, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

#: One entry of a GSRS ``{collection}/{id}/@edits`` answer, as the service
#: spells it: epoch milliseconds and the links an edit publishes.
GSRS_ENTRY = {
    "created": 1693829446344,
    "refid": "736abbe7-e446-42e0-bce0-64c3865eabfe",
    "kind": "ix.ginas.models.v1.ChemicalSubstance",
    "editor": "USER.NAME@ORGANIZATION.COM",
    "comments": "SCS",
    "version": "9",
    "_self": "http://gsrs.test/api/v1/edits(0c490ed9)?view=full",
    "newValue": "http://gsrs.test/api/v1/edits(0c490ed9)/$newValue",
    "diff": "http://gsrs.test/api/v1/edits(0c490ed9)/$diff",
    "oldValue": "http://gsrs.test/api/v1/edits(0c490ed9)/$oldValue",
}


class EditInfoParseTests(unittest.TestCase):
    def test_reads_the_version_and_its_creation_moment(self):
        info = EditInfo.model_validate(
            {"version": "3", "created": "2024-01-02T03:04:05Z"}
        )

        self.assertEqual(info.version, "3")
        self.assertEqual(info.created, CREATED)

    def test_renders_a_numeric_version_as_text(self):
        # The contract promises a string, and ``get`` takes text back as its
        # ``version`` argument, so a JSON number is converted rather than kept.
        info = EditInfo.model_validate({"version": 7, "created": CREATED})

        self.assertEqual(info.version, "7")
        self.assertIsInstance(info.version, str)

    def test_accepts_each_alias_for_the_version(self):
        for alias in ("version", "versionNumber", "versionId", "versionKey", "id"):
            with self.subTest(alias=alias):
                info = EditInfo.model_validate({alias: "2"})
                self.assertEqual(info.version, "2")

    def test_accepts_each_alias_for_the_creation_moment(self):
        for alias in (
            "created",
            "createdDate",
            "createdOn",
            "createdAt",
            "lastUpdated",
            "date",
            "modified",
        ):
            with self.subTest(alias=alias):
                info = EditInfo.model_validate(
                    {"version": "1", alias: "2024-01-02T03:04:05Z"}
                )
                self.assertEqual(info.created, CREATED)

    def test_an_edit_with_no_moment_leaves_created_unset(self):
        # A service that dates nothing still has a history, so the missing
        # moment must not make the whole history unreadable.
        info = EditInfo.model_validate({"version": "1"})

        self.assertEqual(info.version, "1")
        self.assertIsNone(info.created)

    def test_keeps_the_fields_a_service_sends_beyond_the_two_agreed_ones(self):
        info = EditInfo.model_validate(
            {"version": "1", "created": CREATED, "editedBy": "someone"}
        )

        self.assertEqual(info.editedBy, "someone")

    def test_requires_a_version(self):
        with self.assertRaises(ValidationError):
            EditInfo.model_validate({"created": CREATED})

    def test_is_equal_by_value(self):
        self.assertEqual(
            EditInfo(version="1", created=CREATED),
            EditInfo(version="1", created=CREATED),
        )


class EditInfoGsrsEditTests(unittest.TestCase):
    """The ``@edits`` entry GSRS answers ``edits`` with."""

    def test_reads_the_whole_edit_entry(self):
        info = EditInfo.model_validate(GSRS_ENTRY)

        self.assertEqual(info.version, "9")
        self.assertEqual(
            info.created,
            datetime(2023, 9, 4, 12, 10, 46, 344000, tzinfo=timezone.utc),
        )
        self.assertEqual(info.refid, "736abbe7-e446-42e0-bce0-64c3865eabfe")
        self.assertEqual(info.kind, "ix.ginas.models.v1.ChemicalSubstance")
        self.assertEqual(info.editor, "USER.NAME@ORGANIZATION.COM")
        self.assertEqual(info.comments, "SCS")

    def test_reports_the_record_the_entry_is_an_edit_of(self):
        info = EditInfo.model_validate(GSRS_ENTRY)

        self.assertEqual(info.refid, "736abbe7-e446-42e0-bce0-64c3865eabfe")
        self.assertEqual(info.kind, "ix.ginas.models.v1.ChemicalSubstance")

    def test_keeps_no_link_to_the_edit_itself(self):
        # Only the record, its type, and the editor are modelled; the URLs GSRS
        # publishes for an edit are left to ``extra`` under the names the
        # service spells them, rather than carried as fields of their own.
        info = EditInfo.model_validate(GSRS_ENTRY)

        for name in ("self_url", "new_value", "old_value", "diff"):
            self.assertNotIn(name, EditInfo.model_fields)
        self.assertEqual(
            sorted(info.model_extra),
            ["_self", "diff", "newValue", "oldValue"],
        )

    def test_reads_the_timestamp_as_epoch_millis(self):
        # GSRS dates an edit in milliseconds; reading it as seconds would put
        # the moment tens of thousands of years away.
        info = EditInfo.model_validate(GSRS_ENTRY)

        self.assertEqual(info.created.year, 2023)
        self.assertEqual(info.created.tzinfo, timezone.utc)

    def test_reads_a_seconds_timestamp_as_seconds(self):
        info = EditInfo.model_validate(
            {"version": "1", "created": 1700000000}
        )

        self.assertEqual(
            info.created,
            datetime(2023, 11, 14, 22, 13, 20, tzinfo=timezone.utc),
        )

    def test_leaves_an_iso_timestamp_to_pydantic(self):
        info = EditInfo.model_validate(
            {"version": "1", "created": "2024-01-02T03:04:05Z"}
        )

        self.assertEqual(info.created, CREATED)

    def test_the_edit_fields_are_absent_on_a_backend_without_them(self):
        # FHIR names the record and its type but keeps no editor or comment, so
        # the rest must default rather than fail: one model serves both.
        info = EditInfo.model_validate(
            {"version": "1", "created": "2024-01-02T03:04:05Z"}
        )

        self.assertIsNone(info.refid)
        self.assertIsNone(info.kind)
        self.assertIsNone(info.editor)
        self.assertIsNone(info.comments)


if __name__ == "__main__":
    unittest.main()
