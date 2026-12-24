# Methods and definitions

## Slipping household
A household is slipping if it spent something in January to March and less than half as much in October to December.
The rule includes households that stopped shopping completely. Households with no January to March spend can't be
measured and are left out. One half was chosen because it is a clear drop, not a small change. It can be edited in
one place: `slipping_threshold` in `dbt_project.yml`.

## Customer groups
Every household gets three scores from 1 to 4: how recently it shopped, how often, and how much it spent. A score of 4
means the best quarter of households. The scores make five groups:

- Best customers: top quarter for spend, and in the better half for visits and recency.
- High value, gone quiet: upper half for spend, but in the less recent half for their last visit.
- Good customers: the rest of the upper half for spend.
- Small but active: lower half for spend, but shopped recently.
- Small and quiet: lower half for spend, and not recent.

## Contact list
The contact list holds every slipping household, ordered by dollars lost between January to March and October to
December. The household at the top lost the most spend. It is an order for contacting people, not a prediction of who
will come back.

## Campaign types
There are three types, A, B and C. In a Type A campaign, each household got 16 coupons chosen from a larger pool,
based on what it had bought before. In Types B and C, every household in the campaign got all of its coupons.
This comes from the [source guide](https://cran.r-project.org/web/packages/completejourney/vignettes/completejourney.html).

## Coupon use rate
The share of campaign mailings where the household used at least one of that campaign's coupons. One household sent
three campaigns counts as three mailings. The rate shows who used coupons. It does not show extra spending.

## Campaign comparison
Each household sent a campaign is compared with similar households that weren't sent any campaign at that time. Similar
means the same weekly spending band in both of the two four-week blocks before the start. The comparison also adjusts
for exact earlier spend and number of trips.

## Before-campaign check
The same comparison is repeated for the eight weeks before each campaign began. Nothing had been sent, so a fair
comparison should show no gap. Here it does show one, almost as large as the gap during campaigns. The method is
therefore picking up differences between households, and the campaigns can't be given credit for the extra spending.

## Holdout test
A holdout test picks households at random and doesn't send them the campaign. Because chance decides who is left out,
any later gap in spending can be put down to the campaign. This is the recommended next step.

## Spend
Spend is what the shop received for a product, in dollars, after store and coupon discounts. It includes fuel.
