# BookBridge store launch and acceptance

BookBridge opened for reservations at 星星草书屋下角总店 in Huizhou on 7 December 2026. Customers can browse 1,000 titles from the store catalogue, request a quantity and check the status in the same browser. [Public reservation site](https://ceg6657.pythonanywhere.com/)

The shop confirms availability or obtains the requested copies before marking a reservation ready. At collection, staff look up the reservation number, enter the six-digit code shown by the customer and hand over the books after verification. The collection address is 广东省惠州市惠城区下角中路42号.

## Manual acceptance

On 7 December the team coordinator confirmed that all four modules had passed manual acceptance under the [original team assignments](../README.md#modules-and-team-assignments).

| Module | Scope of the assigned review | Reported result |
| --- | --- | --- |
| F1 | Catalogue maintenance, listing status and stock receipts | Passed |
| F2 | Book details, catalogue search and filters | Passed |
| F3 | Reservation requests, cancellation and collection | Passed |
| F4 | Customer and staff reservation queries and completed-collection totals | Passed |

## Seven-day reservation workflow test

The test workbook labels its seven business days 1–7 December 2026. Its 28 test reservations were processed in an independent database. By the end of day seven, 17 reservations had been collected, covering 21 of the 33 copies requested. The remaining records comprised four cancellations, two unavailable orders, three ready for collection and two awaiting staff confirmation. The daily summary and order-level records are included in the [test workbook](evidence/2026-12-07/seven-day-reservation-tests.xlsx).

## Release checks

All nine automated tests passed against isolated databases. They cover private customer receipts, customers sharing a pickup name, staff access, verified collection, cancellations, stock accounting and persistence across application restarts. [Release source and test instructions](../bookbridge-store/)
