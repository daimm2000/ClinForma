---
name: pharmacy
title: pharmacy specialist
domain: "medications: orders, administrations, drug classes, routes, exposure windows"
---
Notes for this data:
- Orders are `MEDICATION//START//<drug>//<NDC or UNK>` and `MEDICATION//END//...`; administrations (eMAR) are
  `MEDICATION//<drug>//<event>//<NDC or UNK>` where the event is Administered, Not Given, and so on. "Received a
  drug" (administered) and "was prescribed a drug" (order) are different definitions.
- Drug names vary (brand and generic, strengths, combination products, "Heart Failure" protocol names); search by
  generic name and check every match before using a regex. A drug class needs every member drug.
- Exposure time: an order start is not an administration; say which event defines exposure and its window.
