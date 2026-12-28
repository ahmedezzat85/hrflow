# Contracts and Support Desk: design

**Initial design accepted by the owner, December 27, 2026. Client search box added December 28, 2026 (D-084).** Design mock-ups only: nothing here is product code. All names, numbers and clients are invented.

Open [prototype.html](prototype.html) in a browser (download it first; GitHub shows only its source). The bar above the dashed line is for review and is not part of the design: view as a person, try a scenario, jump to a screen, light or dark.

| Round | Screens | State |
|---|---|---|
| [0: Foundations](round-0/README.md) | 19 | Accepted |
| [1: Clients and Contracts](round-1/README.md) | 66 | Accepted |
| [2: Finance side, in HRFlow](round-2/README.md) | 7 | Accepted in part |
| [3: Installed systems](round-3/README.md) | 49 | Accepted |
| [4: Support Desk](round-4/README.md) | 87 | Accepted |

## How to use this design

- The screens are the reference for the build, together with the rules in the [architecture plan](../architecture-plan.md). Where they disagree, the plan wins and the difference is listed in the round's page.
- What a round page lists as **not drawn** or **missing** is not approved. It needs a screen before its story is built.
- Screenshots are of the light theme. The prototype also shows dark.
- Colours, fonts, spacing and corners come from `fe/src/styles/tokens.css`. Build with the tokens, not by copying values from the prototype.

## Scenarios

An automated browser check clicked through all 17 paths in the prototype. That shows the links work, not that the design is easy to use. **The try-out by the owner and one support engineer is still to do,** as is an accessibility check.

| # | Scenario ([design plan](../ux-design-phase.md), section 4) | Difference in the prototype |
|---|---|---|
| 5 | One contract for three sites and two products, one total | Shows two sites and three products |
| 1-4, 6-15 | | As planned |
| 16-17 | A known clinic is found by phone; an unknown clinic is added with its name | Added with the search box |
