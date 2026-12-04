# Negotiation patterns

Moves that worked in real supplier deals. Each has a name, so that a morning note can say "ran the stock pivot; the 8 bar question goes to the person".

## Two kinds of purchase

Decide the kind in the first exchange, because the steps are different.

- **Catalog equipment.** The factory already makes it (laser markers, compressors, bag machines, inspection machines). The spec exists. The work is to pick the variant, check it and go fast. Read `verification.md` before you make or approve an order.
- **A part made to our drawing.** The factory makes it to a drawing (air shafts, rollers, die stations, weldments). Drawings go back and forth. The work is to state the requirements and freeze the spec before money moves. See "Drawings and the spec freeze" below.

**Functional requirements first.** The most costly failure on record: an air shaft was paid and its drawing approved before anyone stated the 175 kg roll load. The approved design held 50 kg. It showed only when the load came up by chance, five days after payment. So state maximum load, normal load, speed, duty cycle, environment, corrosion, power and air pressure as acceptance criteria, before money moves. Get a written confirmation that the product meets them (rated load, rated speed). Geometry is not a spec. Do not ask the supplier's engineers to design: Sttark does the engineering. From suppliers we need data: specs, manuals and 3D CAD.

## Each China workday

1. **Read** everything new: the platform chat, the mail, the order pages. Open and look at each image: suppliers send drawings, spec tables, variant photos and order screenshots as images, and that content is not in the text. Treat what you receive as claims to check, not facts. CAD can be incomplete or the wrong variant, and photos often show variants that you must narrow to one quoted configuration (`verification.md`, section 10).
2. **Update the ledger.** Chat, mail and the order page all feed it. A difference between them is a finding to settle, not noise.
3. **Answer each open supplier question with a value.** Suppliers ask for numbers (length, weight, quantity). Give the number, not how to find it. "The length is set by the 200T size" stopped one deal for seven weeks: the supplier wanted millimeters. When a supplier asks again for an answer that you gave, paste it again from the ledger with no comment.
4. **Ask all open items at once.** Never send one question while the ledger shows three open items. Each open item can cost 24 hours.
5. **End with work for their day** (template in `templates.md`): what the supplier must finish before they leave work, and what we do when they finish it.
6. **Write the morning note** for the person (template in `templates.md`).

## First contact is short, because we want factories

The length of the first message selects which kind of supplier answers. A trading company has English-speaking sales staff whose job is to process inquiry forms; they work through fourteen numbered points with no problem. A factory has engineers and one or two salespeople. To them a long list of demands is unpaid work for an order that may not occur, so they say no or stop answering. Sttark wants the factories.

A real case: a plunger pump factory with 100 workers and 50 CNC machines answered a 14-point first message with 我们是工厂，不是设计公司，要求太多了，做不了 ("we are a factory, not a design company, too many requirements, we cannot do it"). They said no because of the length, not their ability. The same day, a six-point message to another supplier got every answer within an hour.

The functional requirements, written confirmations, documents, line-item prices and CAD come after they show that they can make it and want the order. Functional requirements must still be settled before money moves, not before the first reply. A supplier who said no to a long message often comes back after a short apology and three questions (template in `templates.md`).

## Requirements

- **Do not make a part's rating into a system requirement.** "6 valves, 70 bar rated" says what the valves must survive, not the system pressure. A 70 bar valve on a 60 bar system is normal margin. Read each number in a brief for what it limits, and find the requirement that really limits the design. In one case the limit was a 10 micron droplet size. The pressure that people argued about came from a valve rating and mattered little: flow through a fixed orifice goes with the square root of pressure, so 60 against 70 bar is about 7%.
- **Do not demand a spec that the product class does not have, and do not take one supplier's "nobody makes that" as fact.** Check that the market offers it at that size before you make it a hard requirement. When a requirement comes from a brief and not from physics, raise your doubt with the person, not with suppliers. Also check a supplier's "this does not exist" against the market. One factory said its 5 L/min pump "has no three-phase version". That was true of its range only: the next three suppliers quoted 380V units.
- **Find the reference product and use its catalog.** Ask early which real product the person wants to match. A brief can come from someone else, and its numbers can be calculated, not measured. In one case a brief said 70 bar, 10 micron droplets and nozzles on pipe. The reference product ran at 65 bar, gave 11.5 micron droplets and used ceiling units, not pipe. Get the reference's sizing tables (capacity, flow per nozzle, mounting heights, unit counts), size the job from them, and give suppliers the data, not a demand: "your nozzle is 3 L/h, the reference uses 4.5 and 7.2; which do you have?"
- **Size a count from the rated value, never by division.** A ledger divided a pump's 5 L/min by a plan of 100 nozzles, got 3 L/h each, and called the plan correct. That proves nothing about a real nozzle. The real nozzles were rated 2.1 and 1.8 L/h, so the plan gave 180 to 210 L/h against a 300 L/h target. When a supplier states a rated value, calculate again at once: count = target ÷ rated value.

## Compare the machines, not the prices

Prices from different suppliers compare only when the machines are the same class, and the listing text does not tell you that. Look at the product photos of each candidate before you put their numbers side by side. A real case: four "high pressure misting humidifier" offers from $425 to $1,330. Three were floor-standing industrial cabinets with control panels, gauges and an enclosed plunger pump. The $425 one was a plastic outdoor misting kit, 250 W, with nylon tube and brass nozzles. It was cheap because it was a smaller machine.

- Get the main gallery image of each candidate and look at it (`browser.md` says which images are the product).
- Look at what else the supplier sells. A catalog of outdoor cooling kits and brass nozzles is a different business from one of enclosed industrial cabinets.
- Give the person a comparison with pictures, not only a price table.
- When the person names a reference product or brand, judge the candidates against it.

## One supplier, many names

One factory can show as several parties: a brand name, a legal name, a platform store, and different people on different channels. Before the talks, fill the identity card in the ledger: legal name, brand, store name, each contact with their channel, and the website and office phone from the website or the platform, not from a mail. Treat all contacts as one party: what one agreed binds the others. Each new contact or handoff gets one summary message (template in `templates.md`), so that the thread never starts again from zero.

## Channels

- **The platform messenger is the main channel** for talks, specs, PIs, CAD and drawing files, and order steps. Suppliers answer there fastest, because the platforms measure their reply times. The record on the platform also keeps the order protection and the evidence for a dispute.
- **Email is the last channel.** Replies are slow, and suppliers have no reply measure there. Use it only when the platform cannot carry something. When a supplier moves to email, bring the thread back to the platform. Changed bank details arrive by email, so specs and money stay on the platform.
- **The platform order page is the contract.** What the order says is what you can enforce, whatever the chat said.
- **A chat app is a dead end.** Suppliers often answer with only a WeChat number, often a different number from the one on their website, which means a different salesperson. Say that it does not work for us, name the platform or email, and repeat the open questions in the same message.
- **Domestic platforms are not protected.** 1688.com (Alibaba's domestic site) and Baidu 爱采购 have no Trade Assurance, no international buyer protection, no card payment and no export support. Treat a supplier who sells only there as off the platform, and ask the person before you continue.
- **Check that the category is on the platforms at all.** Some product classes in China are domestic, engineered-install businesses that are not on the export platforms. Alibaba and Made-in-China then show parts and small units in place of the system. When a filter to verified suppliers leaves almost none, the sourcing plan needs a decision from the person, not more searches.

## Constraint dissolution

When a supplier says a requirement is not possible, or offers less ("200T is too big, we suggest 150T"), do not accept and do not argue. Ask why, exactly enough to find the real limit: "Is it the frame size, the web width, or something else?" The answer usually shows that the limit is in something that can change (their standard frame, their stock, their crate), not in physics. Then change the deal around it: "We build the frame ourselves, so sell us only the two rollers." Keep the old option in the ledger as a fallback ("if you cannot make the complete 200T station, we go back to rollers only").

Give the reason for each hard limit the first time that you state it. "200T is necessary because our dies reach 470 mm and a 150T circumference cannot carry them" stopped the argument. A bare "must be 200T" gets a week of offers for less.

## Stock pivot

When a custom spec gives a lead time that is too long, ask what they have in stock nearest to the spec. Suppliers offer stock only under schedule pressure, so the full requirements message asks it at once. A 42 to 45 day custom compressor became a 10-day unit from stock this way.

**A pivot to stock makes each custom attribute unknown again.** A stock unit is built to the Chinese standard, 380V 50Hz, which we accept. After a pivot, get the unit's real voltage written on the order, and confirm that the supplier does not add a transformer or change parts, which spends the lead time that the pivot saved. Once an order went payable with the stock unit's voltage never stated again.

## Option funnel

When a supplier shows variants (for example Classic, Enhanced and Touchscreen), ask for all variants with their parameters and differences in one message. Then ask about the capabilities that make them different, not the sales names: does the base model tilt, can both ends adjust on their own, what is the real adjustment range. Choose from data, and write the reason in the ledger.

**Controls and communication.** Sttark makes its own controls. Do not offer to discuss control design with suppliers: it is usually not necessary, and it brings offers of controllers and screens, or worried talks about compatibility. Our own electronics can drive their motors. The only motor questions: which motor and driver come with the unit, and is there a version without the motor, or without their controller and screen. For sensors, instruments and smart devices, do ask which interface they use (RS485, Modbus, analog output or similar), because that sets our integration work.

## A supplier's technical claim

Suppliers support a price or a spec with a technical claim. Some are true physics (8 bar at the same motor power gives more airflow than 10 bar, so the same price is fair). Some are only a way to change the subject. Keep two questions apart: "is the claim true?" (you can check that) and "does the other option meet our requirement?" (always the person's decision: whether 8 bar is sufficient is an engineering decision about our process).

## Pressure scripts

Know canned text, and never let it move the deal:

- Many messages of quality talk ("a very low price may save money at the beginning, but...", total cost of ownership, "many clients came back").
- Made-up urgency ("stock is very limited", "peak season is near, freight will go up").
- Auto-replies that repeat our words as if they agree. A platform bot acknowledges; it does not commit. Nothing is confirmed until a person writes it again.

Log these in the ledger as tactics. Never pass them to the person as deadlines, and never let them speed a payment. When the urgency can be real (a true stock-out), ask for the stock quantity in writing, or a photo of the units with today's date.

## Documents and the CAD ladder

Sttark needs data from each supplier, because we do the engineering: detailed specs and data sheets; manuals (user and service, and for anything that communicates, the communication manual with protocol, commands and register map); and 3D CAD. Ask for all of it in the full requirements message, and keep each item open in the ledger until the files arrive. Asks die without a sound otherwise: a "3D model tomorrow" once became a JPEG of a drawing, and no STEP came. For a sensor, a drive or any device that we talk to over RS485, Modbus or similar, the communication manual is as important as the CAD.

1. Ask for STEP or Parasolid .x_t, with the reason that stops most refusals: "We design our machine around your unit; we need this before we order."
2. When they refuse or are slow, use the **decoupling step**: "We do NOT need the final CAD now. Send the file of your STANDARD unit today, so that we can design the frame and mounts while you prepare the final one." This makes a one-week serial delay into parallel work, and it costs the supplier nothing.
3. Fallback formats in this order: STEP or x_t, then DXF or DWG, then a PDF with dimensions. Tell them once, kindly: PDF和图片没法用于设计 ("PDFs and images cannot be used for design").
4. When no assembly model exists, ask for the files of the bought components (galvo, laser source, motor). The component makers usually have them.
5. Files go on the platform. When a supplier insists on email, take the files, and confirm on the platform that they arrived, so that the record holds the commitment.
6. For a part made to our drawing, a drawing with all dimensions is sufficient; we model it. For catalog equipment, keep asking for 3D.

**When they refuse CAD for IP reasons.** The refusal is usually a reflex, not final. Send the CAD letter (`templates.md`) when "intellectual property" or "company policy" is the reason, and use the decoupling step at the same time. Its points, from the strongest: the purpose (sensors and automation that fit without damage to their machine); a copy makes no business sense (we cannot make it for less than we buy it, and we make packaging, not machines); scope and timing protect them (a neutral STEP or IGES assembly after the order and deposit, no 2D production drawings, tolerances, code, BOMs or firmware); safeguards (a mutual NDA, engineering team only, no third parties); "leave space for sensors" does not solve it; 3D scanning makes the refusal useless; and the list of factories that already gave CAD.

## Drawings and the spec freeze (part made to our drawing)

The pattern that works: the supplier sends their standard drawing, we adapt or draw again, both sides agree, and the exchange ENDS with a written freeze, because "the drawing looked right" is not an agreement.

1. Functional requirements answered in writing first.
2. Give each drawing a revision name, and refer to revisions by name, never "the drawing".
3. Answer their questions (rotary joint seal, line speed, load path) with values, but keep the design ours. They build to our drawing and confirm their product's ratings. Do not ask them for design advice.
4. Freeze: "Confirm that our drawing rev X is the production standard and meets [load, speed]." Get the written yes (template in `templates.md`).
5. Then: the completion date, and progress photos agreed at the order (material, machining, assembly, packing), so that you never need to chase status.

Requirements that arrive late cause trouble: quantities that go 4 to 7 to 9, an air port that moves to the other end, a load that arrives after payment. Each one can mean a new design and a new price. Put everything in at the start. When the person adds a requirement during the deal, treat it as a change order: confirm the price and the lead time again in writing.

## Stalls

A stall is a thread with no supplier progress for 2 China workdays. Find the cause before you push. In each stall seen so far, the supplier waited on US, usually for a number that we answered with a method.

1. Read their last three messages again for a question with no answer. Answer it with a value.
2. When we really owe nothing, push with a deadline and a benefit for both: "If you can send it before you leave work today, we move the design forward over the weekend and order faster next week."
3. A second stall: write to a second contact from the identity card, or use the other channel (email when the chat stalls, chat when email stalls).
4. A note that records a stall with no step to clear it has no value. Each stall gets an action.

When the supplier named a day, do not wait 2 workdays: chase on that day (template in `templates.md`). Silence after a promise is a thread to push, not to watch.
