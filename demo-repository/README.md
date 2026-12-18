# Checkout demo

Run `bun test` here to test the baseline. Run `bun install` and
`bun run typecheck` to check the source with TypeScript.

The dashboard reads a profile, which calls `requireUser`. Checkout calls
`requireUser` directly and sends the result to the receipt builder.

From the project root, run `python scripts/create_demo.py` to make a temporary
Git repository. Its baseline contains this example. The script stages an
email-to-address rename in auth, updates profile without staging it, and
leaves contact untracked. Checkout still reads the old property, so the
temporary copy intentionally has a failing consumer.
