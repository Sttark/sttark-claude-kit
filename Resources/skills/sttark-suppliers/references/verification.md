# Checks before an order is ready to pay

Do not tell the person that an order is ready to pay until each check below passes, or the person accepts its exception. Each order studied (three of three) had at least one difference between the order and the agreed deal, and one order was paid against a design that could not carry its load.

Do the checks on the platform order page itself, not on chat screenshots. The order is the contract; the chat is comment.

## 1. Order against the ledger

Compare each field of the order with what the ledger says was agreed:

- **Title and spec.** The order title carries the full spec: voltage, model variant, key parts, lead time. Put the spec INTO the title where the platform allows it. It is the only place that both sides read again.
- **Ship window.** Platform ship dates are often longer than agreed. Seen: 20 days on the order against 7 agreed; 120 against 50; 60 days with the supplier's own words "I listed a longer delivery time on the platform, but the actual delivery time will be shorter." The rule:
  - Orders of $10K or more: the order is corrected before payment.
  - Below $10K: a longer date can stay, but only after you log the supplier's words with their time in the commitments log. That log is the evidence for a dispute.
- **Quantity, price, terms.** An exact match, or an itemized reason.

## 2. Price

The order total equals the quote math: unit price x quantity + agreed extras. The supplier itemizes any difference in writing before payment. A seen failure: a $657 gap explained as packing boxes that got "slightly" larger. That may be true, but nobody checked. One message would have checked it.

## 3. Changes

A change to material, dimensions or quantity after a quote opens the price again. Ask in both directions: a change that should make it cheaper and did not is as odd as one that made it dearer with no reason.

## 4. Power

For powered equipment:

- The order states the voltage, and it is the factory's standard 380V 50Hz three-phase (the Engineering Handbook rule), or what the person decided for this item.
- No transformer from the supplier, and no change of electrical parts that added lead time.
- After a stock pivot, the voltage of the real unit is unknown until the order states it (`negotiation.md`).

## 5. Values with two readings

Fix in writing, with the PI check (`templates.md`), each value that two people can read in two ways:

- Total adjustment or plus-minus (0.1 mm total, from 0.430 to 0.530, is half the range of ±0.1 mm).
- Diameter or radius; face width or overall length; tonnage or circumference or physical size.
- Each end or both ends together, on anything that adjusts.
- Units: mm or inch, on each drawing.

## 6. Scope of supply

Get a yes or no answer: an assembled working unit, or parts? "The quote says cutting unit but itemizes only three rollers" is the pattern. The question "please reply exactly: with wall plates and full assembly, or rollers only" kept $17K from arriving as loose parts. Also confirm what is NOT included: tooling, spares, installation, start-up support.

## 7. Configuration against the deal

Compare the final PI or order with what was really agreed, also when a teammate made a change on purpose. Seen: a deal for one motorized unit without a support roller became two complete units with support rollers after a handoff. The change was probably on purpose, but nobody compared it. Show the difference to the person as facts: "The PI differs from the agreed configuration in these ways; confirm that they are intended." Never accept it in silence, and never change it back in silence.

## 8. Functional requirements closed (part made to our drawing)

The spec freeze exists in writing: the supplier confirms our drawing rev X as the production standard AND that it meets the stated duty (load, speed). A drawing approval without the requirements sentence is not a freeze. This check would have stopped the 50 kg part sold against a 175 kg requirement before payment, not five days after.

## 9. Shipment

- The terms are EXW, or the PI's "freight within mainland China only" terms. The import guide on docs.sttark.com covers the shipment from there.
- Progress photos agreed (material, machining, assembly, packing), and a completion date stated, so that you never need to chase status.
- When a balance is due before shipment: photos and a video of the finished goods working, before the balance is paid.

## 10. Documents received AND checked

Each item that was a condition of the order is in hand before you say "ready to pay": CAD or drawings with dimensions (they open, in the correct format), specs and manuals, mainly the communication manual for anything that we talk to. Then check them, because supplier files are claims, not facts:

- **Open the CAD and look.** Are the main subassemblies there, or is it an empty shell? Does it match the quoted variant and generation? Do the overall dimensions agree with the spec sheet and the photos? Incomplete or wrong CAD is common, and costly to find after the machine ships.
- **Look at each supplier photo at full size.** Photos often show variants: different guards, frames, screens, roller counts or part brands across their catalog or floor. Each variant is a choice to settle: which configuration is quoted? Get the answer on the order, not only in the chat.
- **Compare the set:** spec sheet, photos, CAD and order text. A difference between them is a finding. The order text wins only after the difference is settled in writing.

An open or unchecked document item stops the order unless the person waives it.

## The report

Give the person a short table: the check, pass, fail or waived, and the evidence (a message quote with its time, or the order field). End with one line: "Safe to pay" or "Not safe to pay: [items]". Never hide a fail in the text.
