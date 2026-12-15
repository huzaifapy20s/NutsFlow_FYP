import unittest

from flask import Flask

from app.utils.api_response import error_response, success_response


class ApiResponseTests(unittest.TestCase):
    def test_success_preserves_empty_lists_and_other_data(self):
        app = Flask(__name__)
        with app.app_context():
            for data in ([], [{"id": 1}], {}, 0, False, ""):
                with self.subTest(data=data):
                    response, status = success_response(data)
                    self.assertEqual(status, 200)
                    self.assertEqual(response.get_json()["data"], data)

    def test_default_data_is_an_object(self):
        app = Flask(__name__)
        with app.app_context():
            for responder in (success_response, error_response):
                with self.subTest(responder=responder.__name__):
                    response, _ = responder()
                    self.assertEqual(response.get_json()["data"], {})

    def test_error_preserves_empty_list_and_status(self):
        app = Flask(__name__)
        with app.app_context():
            response, status = error_response("Invalid input", 422, [])
            self.assertEqual(status, 422)
            self.assertEqual(response.get_json()["data"], [])
            self.assertEqual(response.get_json()["message"], "Invalid input")


if __name__ == "__main__":
    unittest.main()
