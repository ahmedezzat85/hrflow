# Round 0: Foundations

Screens and the user stories they serve ([implementation plan](../../implementation-plan.md)). Click through them in [prototype.html](../prototype.html) ("All screens" list, id in brackets).

- Home is used only to choose an app. After that, apps are switched from the strip on the left, which also appears on HRFlow pages.
- Cards: Contracts, Support Desk, Finance, Payroll, HR, System. Each says what is waiting for the person, or that it cannot be checked.
- **Not drawn:** the account menu (sign out, sign out everywhere, light and dark) and the "sign-in unavailable" message.

## Start: home, app switching and menus

| Screen | Id | Stories |
|---|---|---|
| [Home](screens/Main.webp) | `Main` | SIGN-6c |
| [Home when Contracts is down](screens/HomeDown.webp) | `HomeDown` | SIGN-6c |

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
