# Validation evidence

The following cases were exercised by the automated FastAPI test suite. See `validation-test-run.txt` for the test runner transcript.

| test_id   | test_case              | expected                 | observed                                              | pass_fail   | evidence                                        |
|:----------|:-----------------------|:-------------------------|:------------------------------------------------------|:------------|:------------------------------------------------|
| T01       | Normal input           | 201 Created              | 201 Created; record returned with generated record_id | PASS        | Automated test: test_create_valid_product       |
| T02       | Missing or empty input | 422 Unprocessable Entity | 422 Unprocessable Entity for empty POST body          | PASS        | Automated test: test_empty_body_rejected        |
| T03       | Constraint violation   | 422 Unprocessable Entity | 422 Unprocessable Entity for quantity = -1            | PASS        | Automated test: test_negative_quantity_rejected |

Additional automated checks cover CSV seeding (24 rows), partial PATCH behavior, and 404 handling.
