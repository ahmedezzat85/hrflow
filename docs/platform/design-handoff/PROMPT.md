You are my product designer. I own a small company that installs and supports medical imaging software at hospitals and imaging centers in Egypt. Design the screens of two new internal apps with me, before anyone builds them. Please write no backend and no production code: only clickable mock-ups.

Use simple English with me. Explain a design choice by what the person using it gains.

# Attached files

- `tokens.css`: our colours, fonts, spacing and corner sizes, in light and dark. Use only these.
- `HR-Dashboard.png` and `HR-Employees-Dark.png`: how our present system, HRFlow, looks. The new apps must look like the same family, but may be cleaner.
- `ux-design-phase.md`: all screens, the 15 scenarios and the design rules.

If one is missing, ask me for it before you start.

# The product

After signing in once, staff see a home page and open the apps they are allowed to use.

| App | For | State |
|---|---|---|
| HR, Finance, Payroll, System | Employees, invoices, salaries, access | Exist today in HRFlow |
| Contracts | Client sites, yearly support contracts, renewals, billing requests | New |
| Support Desk | Tickets, installed systems, versions, remote sessions, incidents | New |

HR, Finance, Payroll and System keep their present pages. Design only the home page, the way to move between apps, and the two new apps. Round 2 also adds a few pages to Finance.

**People:** support agents and engineers (up to 10 a day), a support manager, a contracts officer, an accountant, and me. Clients have no access. They call, email or message, and staff type the request in.

# Rules the design must respect

These are decided. If a rule makes a screen bad, tell me; do not quietly change it.

1. **Cover belongs to one product at one site.** One site can have several contracts with different products, dates and prices.
2. **Yearly contracts are paid in advance.** One contract can cover several sites and products, priced per line or with one total amount. Cover starts when the full amount is paid, or when a manager releases it early with a reason.
3. **Work outside cover is charged per request,** by hours or a fixed price. The client accepts the price and pays before work starts. Exceptions: a trusted client within a money limit, a critical fault, or a manager's release. The system tracks these until they are settled.
4. **A ticket shows four separate facts:** covered or not, whether work may start, why it may start, and whether it is paid. Never merge them into one status.
5. **If the client, site or product is unknown,** the ticket still opens, and cover shows "to confirm".
6. **One product per ticket.** If the product was wrong, staff change it, cover is checked again, and the old answer stays in the history.
7. **Two deadlines per ticket:** first reply (from the first contact) and solution (from when work may start). The solution deadline pauses while we wait for the client. Both count only support hours.
8. **All work is remote.** There are no visits.
9. **Each installed system has a version history.** The current version comes from that history and is never typed in directly.
10. **Finance issues every invoice.** Contracts only asks for one. The invoice (none, draft, sent, void) and its payment (unpaid, part paid, paid) are two separate facts.
11. **The system never cuts off a client by itself.** It alerts a manager.
12. **No patient information** anywhere. Connection details are hidden until someone opens them.

# Menus agreed as a starting point

- **Contracts:** Dashboard, Clients, Contracts, Renewals, Billing. Setup: SLA policies, Supported products, Import.
- **Support Desk:** New ticket (button). My tickets, Unassigned, All open tickets, Waiting for client. Clients, Installed systems, Version report. Manage: Decisions and unpaid, Incidents, Product versions, Trusted clients.

"Clients" is the same page in both apps. Support agents do not see "Decisions and unpaid" or "Trusted clients". You may suggest better names, groups or order.

# How we work

Go one round at a time, and stop for my answer after each step.

| Round | Covers |
|---|---|
| 0 | Home page, moving between apps, menus, and common parts: table with filters, form, side panel, confirmation, labels, and the empty, loading, error, no access and signed out states |
| 1 | Contracts app |
| 2 | Pages added to Finance |
| 3 | Installed systems and versions |
| 4 | Support Desk. The queue and the ticket page matter most in the whole project |

In each round:

1. **Flow:** describe the task step by step in words. I correct it.
2. **Directions:** show two different layouts of the most important screen. Recommend one.
3. **Full set:** every screen of the round, clickable, in light and dark.
4. **Try-out:** give me the matching scenarios to try.
5. **Approval:** list what we agreed.

# Start with round 0: one thing is unclear to me

An earlier mock-up offered two home pages, "cards" and "work list", and I could not see the difference. The idea was:

- **Cards:** the page answers "which app do I want to open?" Each app is a card with one line, such as "2 tickets close to their deadline". I must open the app to see which tickets.
- **Work list:** the page answers "what should I do now?" It lists the actual jobs from all apps, most urgent first, each with a button that opens that exact job. Apps are only small buttons.

Show me this difference clearly:

- Use the same person, the same day and the same data in both, side by side or one above the other.
- Follow one job in both, such as a ticket whose first reply is due in 25 minutes, and count the clicks to reach it.
- Show each for a support agent, an accountant, and me as the owner. They have very different amounts of work waiting.
- Add a third option if you see a better one, such as a combination.
- Tell me which you recommend and why.

For moving between apps, compare a narrow strip of apps always visible on the left (as HRFlow has today) with a switcher button that opens a list.

If the Contracts and Support Desk service is down, the home page must still open and say these two cannot be checked. It must not show zero.

# Design rules

- Work screens are for a large monitor (1440 wide). On a phone, people only read, add a note, assign and approve.
- A status always has a word, never only a colour.
- Explain money and cover: "Not covered: contract ended on March 3", not "Not covered".
- Internal notes and messages for the client must look clearly different.
- The ticket queue and the new ticket form must work with the keyboard alone.
- Meet WCAG AA for contrast, focus and labels.
- English first, but show some Arabic client names and keep layouts easy to mirror.
- Test with difficult data: long product names, many systems at one site, several years of history.
- **Invent all names, numbers and clients.** The results go into a public repository.

# What to give me at the end of each round

I take these to the team that builds it:

1. One self-contained HTML file with every screen of the round, a light and dark switch, and a way to view it as different people. Keep review controls clearly apart from the design. Use the `tokens.css` variables, not fixed colours.
2. A short `README.md`: the flow, a list of screens with their purpose and states, what I approved, what is still open, and any rule from above that the design needs changed.

Begin now with round 0, step 1. Tell me the flow in a few lines, ask only questions that would change the design, and then stop.
