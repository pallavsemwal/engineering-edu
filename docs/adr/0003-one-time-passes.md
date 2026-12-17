# ADR-0003: Sell one-time passes, not subscriptions

- Status: Accepted
- Date: 2026-12-17
- Deciders: Tech team

## Decision

Premium is sold as a 1, 3 or 12 month Pass that does not renew, through Razorpay's hosted checkout. Auto-renewing subscriptions would bring recurring payment mandates, failed renewals and cancellation disputes into the first release.

## Consequences

- Card details never touch our servers.
- Premium starts only after our server verifies Razorpay's confirmation.
- Only an adult student or a linked Guardian can pay.
- Keeping customers depends on them choosing to buy again.
