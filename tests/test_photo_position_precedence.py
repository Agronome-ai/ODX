"""The EXIF position wins over the DJI XMP position (BUG-1240).

Our PPK step writes the corrected position to `GPS:GPSLatitude`, `GPS:GPSLongitude` and
`GPS:GPSAltitude` only. The drone's own `drone-dji:` XMP tags still hold the raw fix. So
whenever both are present, EXIF is the corrected one and must survive.

These tests drive `set_attr_from_xmp_tag_if_unset` directly rather than parsing a file,
because the alternative needs a DJI asset carrying BOTH an EXIF position and XMP tags.
This repo has no such asset, and a test that cannot run is indistinguishable from a test
that passes — the failure mode CLAUDE.md section 5 exists for.
"""

import unittest

from modules.photo import ODM_Photo


# Real shapes. The raw values are ~2.4 m from the corrected ones, the shift measured on
# production flight 96bb39b2; the eastern-hemisphere longitude is flight c3931011's.
CORRECTED = {"latitude": 46.812345, "longitude": -62.489123, "altitude": 41.117}
RAW_XMP = {
    "@drone-dji:Latitude": "46.812366",
    "@drone-dji:Longitude": "-62.489095",
    "@drone-dji:AbsoluteAltitude": "43.600",
    "@drone-dji:RelativeAltitude": "+39.90",
}


def _bare_photo(**attrs):
    """An ODM_Photo with no file behind it. The setter touches no other state."""
    photo = ODM_Photo.__new__(ODM_Photo)
    for name in ("latitude", "longitude", "altitude", "relative_altitude"):
        setattr(photo, name, None)
    for name, value in attrs.items():
        setattr(photo, name, value)
    return photo


class TestPositionPrecedence(unittest.TestCase):
    def test_a_corrected_exif_position_survives_the_raw_xmp_tags(self):
        photo = _bare_photo(**CORRECTED)

        photo.set_attr_from_xmp_tag_if_unset("latitude", RAW_XMP, ["@drone-dji:Latitude"], float)
        photo.set_attr_from_xmp_tag_if_unset("longitude", RAW_XMP, ["@drone-dji:Longitude"], float)
        photo.set_attr_from_xmp_tag_if_unset(
            "altitude", RAW_XMP, ["@drone-dji:AbsoluteAltitude"], float
        )

        self.assertEqual(photo.latitude, CORRECTED["latitude"])
        self.assertEqual(photo.longitude, CORRECTED["longitude"])
        self.assertEqual(photo.altitude, CORRECTED["altitude"])

    def test_altitude_is_guarded_too_not_just_the_horizontal_position(self):
        """The correction writes GPSAltitude as well, so leaving altitude unguarded would
        keep throwing the vertical half of it away."""
        photo = _bare_photo(altitude=CORRECTED["altitude"])

        photo.set_attr_from_xmp_tag_if_unset(
            "altitude", RAW_XMP, ["@drone-dji:AbsoluteAltitude"], float
        )

        self.assertEqual(photo.altitude, CORRECTED["altitude"])
        self.assertNotEqual(photo.altitude, 43.600)

    def test_a_photo_with_no_exif_position_still_falls_back_to_xmp(self):
        """Upstream 86ff8067 added the un-prefixed spellings for photos that carry ONLY
        XMP. That was a real fix and this must not undo it."""
        photo = _bare_photo()

        photo.set_attr_from_xmp_tag_if_unset("latitude", RAW_XMP, ["@drone-dji:Latitude"], float)
        photo.set_attr_from_xmp_tag_if_unset("longitude", RAW_XMP, ["@drone-dji:Longitude"], float)
        photo.set_attr_from_xmp_tag_if_unset(
            "altitude", RAW_XMP, ["@drone-dji:AbsoluteAltitude"], float
        )

        self.assertEqual(photo.latitude, 46.812366)
        self.assertEqual(photo.longitude, -62.489095)
        self.assertEqual(photo.altitude, 43.600)

    def test_both_tag_spellings_still_reach_an_unset_attribute(self):
        for spelling in ("@drone-dji:GpsLongitude", "drone-dji:GpsLongitude"):
            with self.subTest(spelling=spelling):
                photo = _bare_photo()
                photo.set_attr_from_xmp_tag_if_unset(
                    "longitude", {spelling: "-62.489095"}, [spelling], float
                )
                self.assertEqual(photo.longitude, -62.489095)

    def test_an_unsigned_xmp_longitude_cannot_flip_the_hemisphere(self):
        """52 flights stored before #790 carry the XMP longitude without its minus sign.
        Their EXIF is correct, so the guard also keeps their map in the right hemisphere."""
        photo = _bare_photo(longitude=-62.489123)

        photo.set_attr_from_xmp_tag_if_unset(
            "longitude", {"@drone-dji:Longitude": "62.489123"}, ["@drone-dji:Longitude"], float
        )

        self.assertEqual(photo.longitude, -62.489123)
        self.assertLess(photo.longitude, 0)

    def test_zero_is_a_real_position_not_a_missing_one(self):
        """0.0 is falsy. A `if not value` guard would read the Greenwich meridian, or an
        altitude at sea level, as "nothing here" and hand the photo back to the raw tag."""
        photo = _bare_photo(longitude=0.0, latitude=0.0, altitude=0.0)

        photo.set_attr_from_xmp_tag_if_unset("longitude", RAW_XMP, ["@drone-dji:Longitude"], float)
        photo.set_attr_from_xmp_tag_if_unset("latitude", RAW_XMP, ["@drone-dji:Latitude"], float)
        photo.set_attr_from_xmp_tag_if_unset(
            "altitude", RAW_XMP, ["@drone-dji:AbsoluteAltitude"], float
        )

        self.assertEqual(photo.longitude, 0.0)
        self.assertEqual(photo.latitude, 0.0)
        self.assertEqual(photo.altitude, 0.0)

    def test_relative_altitude_is_deliberately_left_unguarded(self):
        """Height above takeoff has no EXIF equivalent, so there is nothing to protect and
        the plain setter is still correct for it. Pinned so a later reader does not
        "finish the job" by guarding it too."""
        photo = _bare_photo(relative_altitude=1.0)

        photo.set_attr_from_xmp_tag(
            "relative_altitude", RAW_XMP, ["@drone-dji:RelativeAltitude"], float
        )

        self.assertEqual(photo.relative_altitude, 39.90)


if __name__ == "__main__":
    unittest.main()
