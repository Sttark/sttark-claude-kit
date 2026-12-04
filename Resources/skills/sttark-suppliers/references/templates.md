# Supplier templates

Each template here closed a real deal or fixed a real failure. Change the words to fit, but keep the form: all open items in one message, numbered items, a reason with each hard limit, a deadline in the supplier's workday, and a benefit for both sides.

- One language in each message. The supplier gets only the text in the code block. The English after each Chinese template is for you and the person. Never send it with the Chinese.
- Show the person the full English of what you send, in the chat.
- Short sentences, one idea in each numbered item, no em-dashes. In Chinese, use a plain business style: warm and direct.
- Put the name of the person you work for where a template says [姓名] or [name].

## Standing facts

- Terms: ask for the EXW price. Sttark books the freight, customs and duty with the guide [Importing From China, EXW to Our Door](https://docs.sttark.com/company/manufacturing-technology/engineering/importing-from-china-exw-to-our-door/guide). That guide also gives the consignee line for the commercial invoice and the full list of what to ask and tell a supplier for a shipment.
- Power: the factory's standard 380V 50Hz three-phase power is accepted. No custom 480V or 60Hz build, no transformer from the supplier, and the voltage written on the order.
- Files: send and receive them on the platform. Alibaba and Made-in-China file transfer takes STEP files, drawings and manuals, and keeps the record with the order. Email is the last choice.
- Receiving: our docks take delivery without a liftgate. The supplier needs no unload service.
- A true line to use with care: "We buy equipment from China almost every day."

## Questions for the person before first contact

Ask these before the first supplier message. Ask in batches, as a talk, not as a form. Each answer goes into the ledger and the first messages. Items marked (must) stop first contact until they have an answer. Write each other open item in the ledger as an unknown, and name it in the first morning note.

1. **The item** (must): what do we buy, in one sentence? Catalog equipment, or a part made to our drawing?
2. **Functional requirements** (must for a part made to our drawing, strongly advised for equipment): maximum load, normal load, speed, duty cycle, environment, corrosion, surface treatment. A part that matches the drawing but cannot do the duty is a total loss.
3. **Power** (must for powered equipment): is the factory's standard 380V 50Hz three-phase power correct for this item, as the Engineering Handbook says?
4. **Controls and communication**: by default, do not discuss control methods with suppliers. For a sensor or instrument, which interface do we need (RS485, Modbus, analog or similar)?
5. **Quantity** (must): now, and a true repeat volume.
6. **Hard limits and their reasons** (must): each one with its reason, so that suppliers stop arguing about it.
7. **Options**: which variants or features are a must, and which are nice to have?
8. **Budget**: the maximum, and which matters more here, price or time?
9. **Timeline** (must): the date we need it, and what one week of delay costs.
10. **Documents** (must): is a 3D file (STEP or x_t) necessary before the order, or is a drawing with dimensions sufficient? Which manuals: user, service, and for anything that communicates, the communication manual (protocol, commands, register map)?
11. **Payment** (must): the platform order paid by card is the default. Who gives the go, and which platform buyer account must the order be for?
12. **Decision limits** (must): what may you accept without asking (price within what %, lead time within what range)? What always goes to the person? Who decides when the person is not there, and does that person know?
13. **Other offers**: quotes or suppliers that we already have, so that a comparison is real.

## Deal ledger

One for each supplier deal. It is the one source of truth: update it before you write anything. Save each quote, PI, spec sheet and brochure beside it with a clear name (supplier, date, what it is), mark the old versions, and link the file wherever its numbers show.

```
DEAL: [item, short name]            STATUS: [inquiry / talks / order made / checked / paid / production / shipped]
KIND: [catalog equipment / part made to our drawing]

SUPPLIER IDENTITY
  Legal name:        Brand:        Platform store:
  Contacts: [name, channel, email or handle, role]
  Website and office phone (from the website or the platform, not from a mail):
  Platform order ID:            Buyer account the order is for:

FUNCTIONAL REQUIREMENTS (first message after first contact; not open to change)
  [load / speed / duty cycle / environment / power / pressure, each with its value]
  Supplier confirmed in writing that the product meets them: [yes + date / OPEN]

SPEC (the configuration agreed now)
  [model, options, materials, dimensions, quantity]
  Changes from the configuration first agreed: [none / list, who changed it, confirmed on purpose?]

COMMERCIAL
  Quote math: [unit price x quantity + agreed extras = total]
  Order total:            Difference: [must be zero or itemized]
  Terms: EXW            Ready date:
  Lead time said in chat (with the message time):
  Ship window on the order:      Difference: [corrected / logged for use later]

PAYMENT (references/payment-safety.md)
  One channel, set by the person: [platform order + card / other]
  Who gives the go: [person]     State: [not ready / safe to pay / paid + date / supplier confirmed receipt]

DOCUMENTS (specs / manuals / CAD)
  Asked for: [spec sheet, manuals with the communication manual, CAD formats]
  Received: [files + dates]   OPEN:
  Spec freeze: [our drawing rev X confirmed as the production standard, date / OPEN]

ASSUMPTIONS (each one told to the supplier once, shown to the person)
NOT DECIDED (the person's ideas; not for the supplier)
OPEN QUESTIONS (ours to the supplier)      THEIRS TO US (answer with a value)

COMMITMENTS LOG
  [date, who, the exact words. This is the evidence for a dispute.]
```

## First contact

At most 5 or 6 questions. The long list comes after they show that they can make it and want the order.

```
您好，我是美国 Sttark 公司的[姓名]。我们想采购[产品]。设计由我们自己负责，只需要设备本身。请逐条回复：
1. [决定性问题，例如：你们的泵是柱塞泵吗？]
2. 规格：[尺寸或产能，用对方的单位]
3. EXW 价格（美元）。运输由我们自己安排。
4. 交期：有现货吗？没有的话，生产需要多少天？
5. 报价请注明每一项的型号，并附上所报产品和配件的实物照片。
```

English, for the person only: "Hello, this is [name] from Sttark in the USA. We want to buy [item]. We do the design ourselves and need only the equipment. Please answer each item: 1. [the question that decides if they can do it, for example: is your pump a plunger pump?] 2. Size: [size or capacity, in their units]. 3. EXW price in USD. We arrange the shipping ourselves. 4. Lead time: is it in stock? If not, how many days to make it? 5. Please put the model number on each line of the quote, and attach photos of the real products and parts in the quote."

To a supplier who works in English, send that English text in place of the Chinese.

## Full requirements, after they can make it

```
感谢回复。下面是详细要求，请逐条回复：
一、规格（必须满足，原因附后）：[关键部件或型号要求，加原因]
二、使用要求：[负载、速度、精度等，带数值]。请书面确认你们的产品能满足每一条。
三、电源：我们接受中国标准 380V 50Hz 三相电。请不要配变压器，也不要为了改电压更换电气元件。订单上请写明电压。
四、数量：[X] 台/件
五、现货：与此规格最接近的现货配置是什么？交期多少天？
六、技术资料：请通过本平台发送 (1) 3D模型（STEP 或 Parasolid .x_t），(2) 详细规格书，(3) 说明书（有软件或通讯功能的，请附通讯手册）。我们要把这台设备设计进我们的产线，这是下单的前提。没有3D的话，请先发 DXF 或 DWG。
我们准备好后会很快下单，之后还会有重复订单。
```

English, for the person only: "Thank you for your reply. Here are our detailed requirements. Please answer each item: 1. Spec (must be met, reasons given): [key parts or models, with the reason]. 2. Duty: [load, speed, accuracy and so on, with values]. Please confirm in writing that your product meets each one. 3. Power: we accept the Chinese standard 380V 50Hz three-phase power. Do not include a transformer, and do not change electrical parts for a different voltage. Please write the voltage on the order. 4. Quantity: [X]. 5. Stock: what is the in-stock configuration nearest to this spec, and its lead time? 6. Documents, sent on this platform: (1) 3D model (STEP or Parasolid .x_t), (2) detailed spec sheet, (3) manuals (with the communication manual if it has software or communication). We design this equipment into our line, so we need these before we order. If you have no 3D, send DXF or DWG first. When we are ready we order quickly, and repeat orders follow."

## Part made to our drawing: add the duty block

Put this first in the full requirements message. We do the engineering. They confirm ratings and send data.

```
一、使用要求（最重要，请书面确认你们的产品能满足以下每一条）：
  最大负载：[X] kg    正常负载：[X] kg
  线速度：[X] m/min   使用频率：[连续/间歇]
  环境：[温度/湿度/腐蚀，需要什么防腐处理]
  [其他功能要求]
设计由我们自己负责。我们需要你们提供：详细规格书、说明书（有软件或通讯功能的，请附通讯手册）、3D图纸（STEP 或 x_t）。
```

English, for the person only: "1. Duty (most important; please confirm in writing that your product meets each item): maximum load [X] kg, normal load [X] kg; line speed [X] m/min; use [continuous/intermittent]; environment [temperature, humidity, corrosion, the corrosion treatment needed]; [other functional requirements]. We do the design ourselves. We need from you: a detailed spec sheet, manuals (with the communication manual if it has software or communication), and 3D drawings (STEP or x_t)."

Do not start a drawing exchange before this block has an answer with confirmed ratings.

## Quote line

Put it in each message that asks for a quote. To chase it later costs a round trip.

```
报价请注明每一项的型号，并附上所报产品和配件的实物照片（主机、[主要配件，例如喷嘴、电磁阀、管件、控制器]）。我们要照着确认配置。
```

English, for the person only: "Please put the model number on each line of the quote and attach photos of the real products and parts quoted (main unit, [main parts, for example nozzles, solenoid valves, fittings, controller]). We use them to confirm the configuration."

A model number lets you check a line against a spec sheet and order it again later. A photo of the real item shows if a "high pressure humidifier" is an industrial cabinet or a plastic outdoor misting kit. When a quote comes without them, chase the model numbers first and the photos second.

## End of the session: work for their day

```
今天下班前请完成：
1. [具体交付物，例如：按最终规格在平台创建订单，标题里写清楚 电压/型号/交期]
2. [第二项]
我们明天上午（你们的晚上）会审核。没有问题的话[马上付款/马上确认]。
这样你们明天上班就能[开始备料/安排生产]。
```

English, for the person only: "Before you leave work today, please: 1. [the item, for example: make the order on the platform with the final spec, and put the voltage, model and lead time in its title]. 2. [second item]. We check it in our morning (your evening). If all is correct, we [pay at once / confirm at once]. Then you can [start materials / plan production] when your next day starts."

Write 马上付款 (pay at once) only when the person approved the payment before. This promise speeds a supplier more than any other. A false one destroys it.

## New contact or handoff

Send it in the same exchange that a new contact shows. The new person did not read the thread. Make it unnecessary for them to read it.

```
您好，为了让您快速了解情况，汇总如下：
产品：[产品和关键规格]
数量：[X]    条款：EXW
已确认：[各项及日期]
待办（你们）：[列表]    待办（我们）：[列表]
当前状态：[一句话]
有任何问题请直接在这里问我，我回复很快。
```

English, for the person only: "Hello. So that you can see where things stand, here is a summary. Product: [item and key specs]. Quantity: [X]. Terms: EXW. Confirmed: [items with dates]. Open (yours): [list]. Open (ours): [list]. Status now: [one line]. Ask me any question here directly; I reply quickly."

## "My manager will confirm"

Make the delay into work with a deadline.

```
好的。为了节省时间，请把这些一起带给[经理/工程师]，一次确认完：
[台账里所有未确认的事项，编号列出]
如果今天下班前能全部确认，我们明天上午就可以[下单/付定金]。
```

English, for the person only: "OK. To save time, please take all of these to [the manager / the engineer] and confirm them at one time: [every open item from the ledger, numbered]. If all are confirmed before you leave work today, we can [order / pay the deposit] tomorrow morning."

## Chase on the day they named

```
上次说周一给型号和报价，今天能发过来吗？只要型号、价格、交期三样就行。
```

English, for the person only: "You said Monday for the model and the quote. Can you send it today? Only the model, the price and the lead time."

Two lines: what they promised, and when. No new question, and no list of old ones.

## A supplier who said no to a long message

```
抱歉，上次问题太多了。设计由我们自己负责，只需要设备本身。请先回答三个问题：有没有这个产品？价格多少？交期多少天？
```

English, for the person only: "Sorry, our last message had too many questions. We do the design ourselves and need only the equipment. Please first answer three questions: do you have this product? What is the price? How many days is the lead time?"

## PI or quote check

When a PI or a formal quote arrives, answer in the same session with numbered questions. Use the ones that apply.

```
收到报价，谢谢。有几点需要确认，请逐条回复：
一、供货范围：报价是[整机/组装好的完整单元]，还是[只有零件]？请明确回复"含[墙板/机架]、整机组装"或"只有[零件]"。
二、尺寸参数确认：[调节量 X mm 是总量（从A到B），不是正负X，对吗？]
三、可以去掉的部分：[X] 能否不配？去掉后价格是多少？
四、交期能否缩短？能缩短多少天？
五、下单前请提供带尺寸的PDF总图（3D的STEP或x_t更好）。几天能出？
```

English, for the person only: "We received the quote, thank you. Please answer each point: 1. Scope: is the quote for [the complete assembled unit] or [parts only]? Please reply exactly 'with [wall plates / frame], fully assembled' or '[parts] only'. 2. Dimension check: [the adjustment of X mm is the total (from A to B), not plus or minus X, correct?] 3. Parts we may not need: can [X] be left out? What is the price without it? 4. Can the lead time be shorter? By how many days? 5. Before we order, please send a PDF general drawing with dimensions (a 3D STEP or x_t is better). How many days does it take?"

In item 2, fix each value that has two readings: total or plus-minus, diameter or radius, face width or overall length.

## Spec freeze (part made to our drawing, before any payment)

```
请确认：以我们提供的图纸 [文件名, rev X] 为生产标准，按图生产。
请书面回复"确认按贵司图纸 rev X 生产，满足最大负载 [X] kg [和其他功能要求]"。
确认后请给出预计完成日期，并约定进度照片节点：备料、加工、装配、包装。
```

English, for the person only: "Please confirm that our drawing [file name, rev X] is the production standard, and that you make the part to it. Please reply in writing: 'Confirmed: we make it to your drawing rev X, and it meets the maximum load of [X] kg [and the other functional requirements].' After that, please give the expected completion date, and agree progress photos at these steps: material, machining, assembly, packing."

A drawing approval without the requirements sentence is not a freeze.

## Order request

When the talks agree, close the same way each time: "Please make the order on [Alibaba / Made-in-China] for [the buyer account that the person named], with [the exact spec summary] and your fastest lead time. We check it in our morning and pay by card on the platform." Then do the checks in `verification.md` before you tell the person that it is ready to pay.

## CAD letter (when a supplier refuses 3D CAD for IP reasons)

It worked many times, also on whole machines that cost hundreds of thousands of dollars. Send the Chinese version alone. The English version is for the person, or for a supplier who works in English; never both in one message. Keep the list of factories current: add each supplier who agrees, because the named list is what reassures most. While the letter does its work, still ask for the file of their standard unit today (the decoupling step in `negotiation.md`).

English version:

```
Important Additional Request - 3D CAD Models:

I'll explain why we need complete 3D CAD models of the machine after our purchase. Our company buys machines and enhances them with sensors and automation systems. These improvements:

* Monitor product quality during production
* Speed up the changeover between different orders
* Reduce errors and waste
* Increase the overall value of your machines for our specific needs

To make these improvements efficiently and safely, we need complete 3D CAD models of the machines we purchase. This allows us to:

* Design perfect-fitting attachments without damaging your machines
* Plan modifications without disassembling equipment
* Ensure our additions do not interfere with machine operation
* Complete installations faster with less production downtime
* Create a more professional finished product

This is not about copying your design. It would make no business sense for us to manufacture your machine: we cannot build it for the same price or less than we can buy it from you. Our expertise and focus are in package production, not machine manufacturing. We buy your machines because of their quality and value; the CAD models simply help us add value to your machine after purchase.

Timing and scope that protect your IP and keep the project moving:

* When: Please share the CAD after we place the order and pay the deposit, while you are building the machine. This lets us design our add-ons in parallel, so installation is quick after delivery.
* What: A complete 3D assembly in a neutral format (e.g., STEP/IGES) sufficient for envelope, interfaces, mounting features, and service clearances. We are not asking for 2D manufacturing drawings, tolerances, PLC/servo code, BOMs, or firmware.
* Use and safeguards: We will sign a mutual NDA and restrict access to our engineering team only. We will not use your CAD to manufacture machines or spare parts, and we will not share it with third parties.

Practically, we add barcode scanners, splice detectors, camera inspection, and similar sensors after we operate the machine and see the best locations. Asking you to "leave space" in advance does not solve this; CAD is what lets us place additions precisely without interfering with your design and without extra rework for your team.

We trust you are aware of the growing popularity of "digital twins" and the benefits of manufacturers sharing CAD models with end users. In addition, with the advancement of 3D scanning technology, the value of the CAD models decreases constantly, and restricting them does little to prevent design copying anyway; it only inconveniences the end users who want to extend the machines for their own use.

We would be happy to sign any confidentiality agreements needed to protect your intellectual property.

For your confidence, several Chinese manufacturers have already agreed or provided CAD for larger and more expensive machines, including:

* EcooGraphix (https://www.ecoographixsolution.com/)
* Vorey (https://www.voreychina.com/)
* Daba Machinery (http://www.dabamachine.com.cn/)
* Hebei Haosen Leituo Machinery (https://www.hsbagmachinery.com/)
* ZOMAGTC Machinery (https://www.zomachine.com/)

This should put your team at ease that we are trustworthy and that there is a clear precedent for this practice.

Please let us know what additional information would help support this request. This arrangement would benefit both our companies' growth and success.

Thank you for your consideration and assistance with this important project.
```

Chinese version:

```
关于3D CAD模型的重要补充请求：

我想说明一下为什么我们在购买后需要整机的完整3D CAD模型。我们公司购买设备后，会加装传感器和自动化系统进行升级。这些升级可以：

* 在生产过程中监控产品质量
* 加快不同订单之间的换单速度
* 减少错误和浪费
* 让贵司的设备在我们的应用中发挥更大价值

为了高效、安全地完成这些升级，我们需要所购设备的完整3D CAD模型。这让我们能够：

* 设计完全贴合的附加装置，不损伤贵司设备
* 无需拆机即可规划改装
* 确保加装部分不干涉设备运行
* 缩短安装时间，减少停产
* 使最终成品更专业

这不是要复制你们的设计。我们自己制造你们的机器毫无商业意义：我们的制造成本不可能等于或低于向你们采购的价格。我们的专长和主业是包装生产，不是设备制造。我们购买你们的机器正是因为它的质量和性价比；CAD模型只是帮助我们在购买后为设备增加价值。

在时间和范围上保护贵司知识产权，同时保证项目推进：

* 时间：下单并支付定金后、贵司生产期间提供即可。这样我们可以并行设计加装件，设备到货后快速安装。
* 范围：中性格式（STEP/IGES）的整机3D装配体，能看清外形包络、接口、安装特征和维护空间即可。我们不要求2D加工图、公差、PLC/伺服程序、BOM清单或固件。
* 使用与保障：我们愿意签署双方保密协议（NDA），仅限我们工程团队使用。我们不会用贵司CAD制造整机或备件，也不会提供给任何第三方。

实际操作中，我们会在设备运行后确定最佳位置，再加装条码扫描器、接头检测器、相机检测等传感器。提前"预留空间"解决不了这个问题；只有CAD才能让我们精确布置加装件，既不干涉你们的设计，也不给你们团队增加返工。

相信贵司也了解"数字孪生"日益普及的趋势，以及设备制造商向最终用户提供CAD模型的好处。而且随着3D扫描技术的进步，CAD模型的保密价值在不断下降，限制提供并不能真正防止抄袭，只会给想要自行扩展设备的最终用户带来不便。

为保护贵司知识产权，我们乐意签署任何所需的保密协议。

为了让贵司放心：多家中国制造商已经为更大、更贵的设备同意或提供了CAD，包括：

* EcooGraphix (https://www.ecoographixsolution.com/)
* Vorey (https://www.voreychina.com/)
* Daba Machinery (http://www.dabamachine.com.cn/)
* Hebei Haosen Leituo Machinery (https://www.hsbagmachinery.com/)
* ZOMAGTC Machinery (https://www.zomachine.com/)

相信这能让贵司团队放心：我们值得信赖，而且这种做法已有明确先例。

如需其他材料来支持这项请求，请随时告诉我们。这个安排将有利于我们两家公司的共同发展。

感谢贵司的考虑与支持。
```

## Morning note to the person

Put decisions first. A supplier who waits on our decision comes before all but payment safety.

```
[SUPPLIER / ITEM], morning note

DECISIONS NEEDED (the supplier waits on these):
1. [question. Options: A / B, with a link to a picture of each. Recommendation and reason.]

WHAT CHANGED: [what moved overnight]
DIFFERENCES: [order against chat, price gaps, configuration changes; each with its evidence]
ASSUMPTIONS: [the list, so the person can correct one]
EXPECTED FROM THE SUPPLIER TODAY: [list]
LEDGER: [link]
```
