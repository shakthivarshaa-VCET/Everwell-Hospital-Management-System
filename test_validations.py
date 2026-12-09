"""Small validation checks for Everwell HMS. Run: py -m unittest test_validations"""
import unittest
from app import (
    validate_patient_details,
    validate_doctor_details,
    parse_non_negative_amount,
)


class ValidationTests(unittest.TestCase):
    def test_valid_patient(self):
        self.assertIsNone(validate_patient_details(
            "Ravi Kumar", "22", "Male", "9876543210", "Stomach pain"
        ))

    def test_negative_age_is_rejected(self):
        self.assertIsNotNone(validate_patient_details(
            "Sumi", "-3", "Female", "9876543210", "Chest pain"
        ))

    def test_invalid_phone_is_rejected(self):
        self.assertIsNotNone(validate_patient_details(
            "Ravi", "22", "Male", "12345", "Fever"
        ))

    def test_invalid_gender_is_rejected(self):
        self.assertIsNotNone(validate_patient_details(
            "Ravi", "22", "Other-than-valid", "9876543210", "Fever"
        ))

    def test_negative_doctor_fee_is_rejected(self):
        self.assertIsNotNone(validate_doctor_details(
            "Dr Arun Kumar", "General Health", "09:00 AM - 05:00 PM", "-1"
        ))

    def test_negative_bill_amount_is_rejected(self):
        amount, error = parse_non_negative_amount("-100", "Room charges")
        self.assertIsNone(amount)
        self.assertIsNotNone(error)

    def test_valid_bill_amount(self):
        self.assertEqual(parse_non_negative_amount("250", "Room charges"), (250, None))


if __name__ == "__main__":
    unittest.main()
