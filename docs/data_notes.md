# Data notes

Source: [completejourney](https://github.com/bradleyboehmke/completejourney) (package licence CC0), prepared from the
Complete Journey files published by 84.51° and [dunnhumby](https://www.dunnhumby.com/source-files/).
The loader pins one commit and checks each file's SHA-256.

## What to know before quoting a number

| Fact | What the project does |
| --- | --- |
| The source doesn't say whether the data is real or simulated. | Results are described as findings about this dataset, not a named retailer. |
| **The dates are not the real dates.** The [package's script](https://github.com/bradleyboehmke/completejourney/blob/master/data-raw/prep-data.R) takes one year out of a two-year study and relabels its first day as 1 January 2017. Seconds are filled in, and purchases on 25 December were removed. | Dates are used for order and gaps between events. No claim is made about 2017, holidays or seasons. |
| Households are frequent shoppers. | Results don't describe all customers. |
| 189 of 2,469 households spent nothing in January to March. | They can't have a "change since January", so they are left out of the slipping rate and counted separately. |
| Only 801 households have personal details. | The rest are labelled "Not known". |
| 4,836 purchase lines (17 products, $172.57) have a product missing from the product table. | Kept in all totals as "Unknown product". A test reports the count on every run. |
| The coupon table repeats 4,872 rows exactly. | Repeats are removed in `stg_coupon_products`. |
| Times are stored in UTC. | Converted to New York time, the zone the package uses, before days and months are worked out. |
| Fuel is recorded in much larger quantities than groceries. | `quantity` is kept but not used in any metric. |
| 8 of 27 campaigns start before or end after the year. | Marked with `is_fully_in_data = false`. |
| The store promotions table (20.9 million rows) isn't loaded. | Left out of the first version. |

## Campaigns weren't sent at random

Households that were sent at least one campaign spent $2,602 each over the year. The other 910 spent $593. The gap can't be
read as the effect of campaigns, because better customers may have been picked for them. The coupon use rate has the
same limit: it shows who used a coupon, not whether the campaign raised spending.
