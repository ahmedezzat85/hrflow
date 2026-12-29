# Contracts and Support Desk: design

**Initial design accepted by the owner, December 27, 2026. Client search box added December 28, 2026 (D-085), the client screens with it (D-086), the M5 screens for contracts and cover (D-087), and a new Home page (D-088).** Design mock-ups only: nothing here is product code. All names, numbers and clients are invented.

Open [prototype.html](prototype.html) in a browser (download it first; GitHub shows only its source). The bar above the dashed line is for review and is not part of the design: view as a person, try a scenario, jump to a screen, light or dark.

| Round | Screens | State |
|---|---|---|
| [0: Foundations](round-0/README.md) | 38 | Accepted; [Home](round-0/home.md) redesigned |
| [1: Clients and Contracts](round-1/README.md) | 295 | Accepted, with the [M5 screens](round-1/m5-screens.md) |
| [2: Finance side, in HRFlow](round-2/README.md) | 14 | Accepted, with the [M6 screens](round-2/m6-screens.md) |
| [3: Installed systems](round-3/README.md) | 49 | Accepted |
| [4: Support Desk](round-4/README.md) | 87 | Accepted |

## How to use this design

- The screens are the reference for the build, together with the rules in the [architecture plan](../architecture-plan.md). Where they disagree, the plan wins and the difference is listed in the round's page.
- What a round page lists as **not drawn** or **missing** is not approved. It needs a screen before its story is built.
- Screenshots are of the light theme. The prototype also shows dark.
- Colours, fonts, spacing and corners come from `fe/src/styles/tokens.css`. Build with the tokens, not by copying values from the prototype.

## Scenarios

An automated browser check clicked through all 20 paths in the prototype. That shows the links work, not that the design is easy to use. **The try-out by the owner and one support engineer is still to do,** as is an accessibility check.

| # | Scenario ([design plan](../ux-design-phase.md), section 4) | Difference in the prototype |
|---|---|---|
| 5 | One contract for three sites and two products, one total | Shows two sites and three products |
| 1, 3-4, 6-7, 9-15 | | As planned |
| 2, 8 | Is a product covered; which sites are behind | Start from "Find a client" and from the sites list, as the Directory pages are gone |
| 16-20 | Client found by phone; unknown clinic added; distributor's client gets a cloud product; second site; two people edit one site | Added with the client screens |
