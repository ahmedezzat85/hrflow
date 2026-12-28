# Round 0: Foundations

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- **Home was redesigned on December 28, 2026 (D-088):** [Home page](home.md).
- Home is used only to choose an app. After that, apps are switched from the strip on the left, which also appears on HRFlow pages.
- Cards: Contracts, Support Desk, Finance, Payroll, HR, System. Each says what is waiting for the person, or that it cannot be checked.
- **Account menu** (initials, top right): light and dark, sign out, sign out everywhere. "Sign-in unavailable" keeps what was typed on the screen.
- The account menu, the sign-out screens and the two sign-in screens were drawn later and are approved too (D-079).
- **Differs from the plan, and the plan wins:** in "Sign-in unavailable", the buttons that save something ("Start session", "Wait", "Resolve") look usable; the built screen switches them off. In "People and access", a support agent may also do everything the contracts officer can, see amounts, and price extra work.

## Start: home, app switching and menus

| Screen | Id | Stories |
|---|---|---|
| [Home](screens/Main.webp) | `Main` | SIGN-6c, redesigned by SIGN-6f |
| [Home when Contracts is down](screens/HomeDown.webp) | `HomeDown` | Later, with the Contracts counts |
| [Every other Home screen](home.md#screens) | | SIGN-6f |

## Common states

| Screen | Id | Stories |
|---|---|---|
| [Empty](screens/Empty.webp) | `Empty` | SIGN-6b; every list screen |
| [Loading](screens/Loading.webp) | `Loading` | SIGN-6b; every list screen |
| [Error](screens/Error.webp) | `Error` | SIGN-6b; every list screen |
| [No access](screens/NoAccess.webp) | `NoAccess` | SIGN-3c, SIGN-6b |
| [Signed out](screens/SignedOut.webp) | `SignedOut` | SIGN-3c |

## Settings and new ticket

| Screen | Id | Stories |
|---|---|---|
| [People and access](screens/Access.webp) | `Access` | SIGN-1b |

## Account menu, signing out, and sign-in unavailable

| Screen | Id | Stories |
|---|---|---|
| [Account menu in Contracts](screens/AccountMenu.webp) | `AccountMenu` | SIGN-4b |
| [Account menu in Support Desk](screens/AccountDesk.webp) | `AccountDesk` | SIGN-4b |
| [Account menu on Home](screens/HomeAccount.webp) | `HomeAccount` | SIGN-4b |
| [Account menu on a phone](screens/PhoneAccount.webp) | `PhoneAccount` | SIGN-4b |
| [Confirm: sign out everywhere](screens/SignOutAll.webp) | `SignOutAll` | SIGN-4b |
| [Signed out of Contracts and Support](screens/SignedOutApps.webp) | `SignedOutApps` | SIGN-4b |
| [Signed out of HRFlow](screens/SignedOutHome.webp) | `SignedOutHome` | SIGN-4b |
| [Signed out everywhere](screens/SignedOutAll.webp) | `SignedOutAll` | SIGN-4b |
| [Signed out here only](screens/SignOutPartial.webp) | `SignOutPartial` | SIGN-4b |
| [Sign-in unavailable: what you typed stays](screens/SigninDown.webp) | `SigninDown` | SIGN-3c |
| [Sign-in is back](screens/SigninBack.webp) | `SigninBack` | SIGN-3c |
