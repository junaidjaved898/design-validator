# Flow specs

One section per flow. The validator compares the screens in the Figma link against
the matching flow and reports anything missing. Replace the example with your own.

## Every flow must have these states
- Empty state (no data yet)
- Loading state
- Error state (network / validation / server)
- Success confirmation
- Permission denied / logged out, where relevant

## Example: Checkout  (TEMPLATE - replace)
Steps, in order:
1. Cart review
2. Shipping address
3. Payment method
4. Order review
5. Confirmation

Required extras: payment failed screen, address validation error, empty cart.
Rules: user can go back from every step; no step may be a dead end.
