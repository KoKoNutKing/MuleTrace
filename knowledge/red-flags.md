---
source: internal
doc: MuleTrace red flag catalogue
url: ""
lang: en
---

<!-- DRAFT. One section per red flag. Keep codes in sync with docs/redflag-table.md
     and with the Detector names in detectors/. Vietnamese version lives in
     red-flags.vi.md with the same codes. -->

## RF-STRUCT: Transfers split just under a threshold

Several transfers slightly below a reporting or biometric verification threshold are sent
or received within a few hours, so that no single transfer triggers automated review or
strong authentication controls. This pattern is characteristic of structuring (smurfing)
and is checked by the `structuring` detector.

## RF-PASS: Rapid pass-through

Funds leave an account minutes after they arrive, leaving a near-zero residual balance.
Rapid pass-through is typical of intermediary mule accounts operated solely to move
illicit proceeds one layer further before the source institution can freeze the transfer.
Checked by the `rapid_pass_through` detector.

## RF-FANOUT: Fan-out to many new counterparties

One account disperses funds to many counterparties it has never transacted with before
within a short time window. Fan-out is commonly used right after an account receives fraud
proceeds to split money across a network of downstream mules. Checked by the `fan_out`
detector.

## RF-FANIN: Fan-in from many senders

Many unrelated or newly linked sender accounts transfer funds into a single collecting
account within a short window. Fan-in often represents the collection stage of a mule
network consolidating proceeds from multiple victims or lower-tier mules. Checked by the
`fan_in` detector.

## RF-SCATTER: Scatter-gather

Funds are split from an origin account across several intermediary mule accounts and later
reconsolidated into a single downstream account within a bounded time window. Scatter-gather
combines fan-out and fan-in to obscure the direct link between sender and beneficiary.
Checked by the `scatter_gather` detector.

## RF-CYCLE: Circular flow

Funds travel through a chain of intermediary accounts and return to the account where they
originated within a short window. Circular flows (round-tripping) are used to fabricate
legitimate turnover, test mule routes, or disguise the original source of funds. Checked
by the `cycle` detector.

## RF-SHARED: Shared identifiers

Accounts held under different personal identities are operated from the same mobile device,
phone number, or IP address. Shared technical identifiers indicate centralized control of
multiple nominal holders inside a coordinated mule network. Checked by the `shared_device`
detector.

## RF-DORMANT: Sudden activity on a dormant account

An account with little or no transaction history for months suddenly receives and forwards
high-value transfers in rapid succession. Dormant accounts are frequently recruited,
bought, or compromised for short-lived layering bursts. Knowledge-only indicator (no
dedicated Cypher detector).

## RF-PROFILE: Transactions inconsistent with customer profile

Observed transaction volume, frequency, or transfer size sharply exceeds the customer's
declared occupation, income, or historical baseline without supporting documentation.
Investigators review KYC records alongside threshold-splitting activity. Knowledge-only
indicator.

## RF-CASH: Unexplained cash-intensive turnover

Frequent large cash deposits or ATM withdrawals occur with no plausible link to a
cash-generating business, often immediately preceding or following electronic transfers.
Used to break the digital audit trail during placement or integration. Knowledge-only
indicator.

## RF-CRYPTO: Rapid conversion to virtual assets

Incoming transfers from multiple unrelated senders are swiftly routed to peer-to-peer
crypto traders, OTC brokers, or virtual-asset platforms to exit the domestic banking rail.
Rapid bank-to-crypto hops complicate cross-border tracing and recovery. Knowledge-only
indicator.

## RF-NOMINEE: Nominee or rented mule account

An account is opened by a student, worker, or third-party nominee who hands over credentials,
SIM cards, or banking tokens to an organizer in exchange for a fee. Nominee accounts form
the operational backbone of organized mule networks. Knowledge-only indicator.

## RF-OFFSHORE: Shell or high-risk cross-border transfers

Funds are routed internationally to newly formed shell companies or high-risk jurisdictions
with vague payment narratives and no verifiable underlying trade or invoice. Often paired
with domestic cash or layering activity. Knowledge-only indicator.
