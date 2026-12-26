# Duplicate and conflict review

Nothing here has been deleted, merged or rewritten. Each group needs a human decision; the system never picks a winner.

## 1. How records were classified

| Class | Meaning | Action |
|---|---|---|
| EXACT_DUPLICATE | identical in every substantive field | link to a canonical record (reversible) |
| POSSIBLE_VERSIONS_OF_SAME_POLICY | same title/scenario/requirements, different version label | confirm lineage, then archive the older version |
| SAME_TITLE_DIFFERENT_REQUIREMENTS | same title and scenario, requirements differ | reviewer chooses or reconciles |
| SAME_TITLE_DIFFERENT_SCENARIO | same title, different category/subcategory | normally legitimate; rename if confusing |
| LEGITIMATELY_SHARED_TEMPLATE_TEXT | same `policy_text`, different steps/requirements | no action |

## 2. Counts

* Exact duplicate record groups: **0** → no consolidation is justified.
* Title groups by class: `{"EXACT_DUPLICATE": 0, "POSSIBLE_VERSIONS_OF_SAME_POLICY": 0, "SAME_TITLE_DIFFERENT_REQUIREMENTS": 79, "SAME_TITLE_DIFFERENT_SCENARIO": 0}`
* Scenario groups with conflicting requirements: **68** covering **449** policies.
* Near-duplicate pairs (cosine ≥ 0.90, not identical): **171** (informational).

## 3. Conflicting scenario groups (one decision each)

A group is *conflicting* when its members differ in prerequisites, escalation, priority, owner or step count. Publishing more than one member of an unresolved group is blocked, and NOVA declines to answer if two live members both match.

| Category | Scenario | Size | Differing fields | Dataset statuses | Policy IDs |
|---|---|---:|---|---|---|
| Access permissions | Access revocation | 4 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 1} | POL0110 POL0195 POL0246 POL0331 |
| Access permissions | Role-based access | 6 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 3} | POL0059 POL0144 POL0161 POL0212 POL0229 POL0263 |
| Access permissions | Shared drive permissions | 9 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 6, "draft": 3} | POL0008 POL0025 POL0042 POL0076 POL0093 POL0280 POL0297 POL0365 POL0382 |
| Access permissions | System access request | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 3} | POL0127 POL0178 POL0314 POL0348 POL0399 POL0416 POL0433 POL0450 |
| Asset management | Asset issuance | 11 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 7, "draft": 4} | POL0043 POL0060 POL0094 POL0145 POL0162 POL0196 POL0230 POL0247 POL0349 POL0366 POL0383 |
| Asset management | Asset return | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 4, "draft": 2} | POL0009 POL0026 POL0128 POL0179 POL0298 POL0332 |
| Asset management | Asset tagging | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 2} | POL0111 POL0264 POL0281 POL0315 POL0417 |
| Asset management | Inventory audit | 4 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 2, "draft": 2} | POL0077 POL0213 POL0400 POL0434 |
| Cloud services | Cloud backup | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 5, "pending_review": 2} | POL0007 POL0092 POL0160 POL0211 POL0279 POL0364 POL0398 |
| Cloud services | Cloud storage access | 8 | prerequisites, escalation_conditions, priority, step_count | {"draft": 6, "pending_review": 2} | POL0024 POL0075 POL0143 POL0177 POL0296 POL0347 POL0415 POL0432 |
| Cloud services | SaaS provisioning | 4 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 1} | POL0109 POL0126 POL0262 POL0330 |
| Cloud services | Storage quota | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 7, "draft": 1} | POL0041 POL0058 POL0194 POL0228 POL0245 POL0313 POL0381 POL0449 |
| Cybersecurity and phishing | Device compromise | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 3, "draft": 3} | POL0040 POL0108 POL0278 POL0346 POL0380 POL0431 |
| Cybersecurity and phishing | Malware suspected | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 7} | POL0006 POL0023 POL0091 POL0159 POL0210 POL0261 POL0295 |
| Cybersecurity and phishing | Phishing report | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 2} | POL0057 POL0074 POL0125 POL0227 POL0244 |
| Cybersecurity and phishing | Security awareness | 9 | prerequisites, escalation_conditions, priority, step_count | {"draft": 7, "pending_review": 2} | POL0142 POL0176 POL0193 POL0312 POL0329 POL0363 POL0397 POL0414 POL0448 |
| Data privacy | Consent management | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 4, "draft": 2} | POL0033 POL0067 POL0135 POL0152 POL0220 POL0254 |
| Data privacy | Data access request | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 1} | POL0050 POL0118 POL0203 POL0288 POL0305 POL0373 |
| Data privacy | Data retention query | 10 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 5} | POL0016 POL0084 POL0101 POL0169 POL0186 POL0237 POL0339 POL0356 POL0424 POL0441 |
| Data privacy | PII handling | 4 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 3, "draft": 1} | POL0271 POL0322 POL0390 POL0407 |
| Email and communication | Calendar sharing | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 3, "draft": 3} | POL0089 POL0106 POL0276 POL0395 POL0429 POL0446 |
| Email and communication | Distribution lists | 6 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 3} | POL0021 POL0055 POL0072 POL0140 POL0225 POL0378 |
| Email and communication | Mailbox setup | 7 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 4, "draft": 3} | POL0038 POL0157 POL0174 POL0208 POL0242 POL0310 POL0361 |
| Email and communication | Spam filtering | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 7, "draft": 1} | POL0004 POL0123 POL0191 POL0259 POL0293 POL0327 POL0344 POL0412 |
| Facilities support | AC/lighting issue | 9 | prerequisites, escalation_conditions, priority, step_count | {"draft": 6, "pending_review": 3} | POL0015 POL0100 POL0185 POL0219 POL0304 POL0355 POL0389 POL0406 POL0440 |
| Facilities support | Meeting room booking | 2 | prerequisites, escalation_conditions, step_count | {"draft": 2} | POL0032 POL0287 |
| Facilities support | Parking access | 10 | prerequisites, escalation_conditions, priority, step_count | {"draft": 6, "pending_review": 4} | POL0049 POL0066 POL0083 POL0117 POL0134 POL0168 POL0270 POL0321 POL0338 POL0372 |
| Facilities support | Seating request | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 2} | POL0151 POL0202 POL0236 POL0253 POL0423 |
| Finance and procurement routing | Invoice query | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 1} | POL0031 POL0167 POL0286 POL0371 POL0439 |
| Finance and procurement routing | Purchase requisition | 3 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 2, "draft": 1} | POL0099 POL0235 POL0320 |
| Finance and procurement routing | Reimbursement claims | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 3, "draft": 3} | POL0082 POL0133 POL0303 POL0337 POL0388 POL0422 |
| Finance and procurement routing | Vendor onboarding | 12 | prerequisites, escalation_conditions, priority, step_count | {"draft": 6, "pending_review": 6} | POL0014 POL0048 POL0065 POL0116 POL0150 POL0184 POL0201 POL0218 POL0252 POL0269 POL0354 POL0405 |
| HR support routing | Benefits enrollment | 6 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 3} | POL0013 POL0047 POL0081 POL0285 POL0302 POL0353 |
| HR support routing | Grievance redressal | 7 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 6, "draft": 1} | POL0030 POL0098 POL0132 POL0149 POL0183 POL0421 POL0438 |
| HR support routing | Payslip query | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 2} | POL0064 POL0217 POL0251 POL0268 POL0319 |
| HR support routing | Policy clarification | 8 | prerequisites, escalation_conditions, priority, step_count | {"draft": 5, "pending_review": 3} | POL0115 POL0166 POL0200 POL0234 POL0336 POL0370 POL0387 POL0404 |
| Hardware and laptop support | Battery replacement | 4 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 1} | POL0154 POL0290 POL0358 POL0375 |
| Hardware and laptop support | Laptop repair | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 5, "pending_review": 2} | POL0001 POL0120 POL0137 POL0188 POL0239 POL0256 POL0307 |
| Hardware and laptop support | Monitor setup | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 3} | POL0018 POL0052 POL0086 POL0103 POL0222 POL0392 POL0426 POL0443 |
| Hardware and laptop support | Peripheral issues | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 3} | POL0035 POL0069 POL0205 POL0273 POL0324 POL0341 POL0409 |
| Incident reporting | Data breach report | 9 | prerequisites, escalation_conditions, priority, step_count | {"draft": 7, "pending_review": 2} | POL0068 POL0102 POL0136 POL0170 POL0187 POL0255 POL0391 POL0408 POL0442 |
| Incident reporting | Near-miss report | 4 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 2, "draft": 2} | POL0034 POL0323 POL0340 POL0357 |
| Incident reporting | Security incident | 6 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 2} | POL0017 POL0204 POL0221 POL0238 POL0289 POL0306 |
| Incident reporting | Workplace incident | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 6, "pending_review": 1} | POL0051 POL0085 POL0119 POL0153 POL0272 POL0374 POL0425 |
| Leave and attendance support | Attendance correction | 5 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 3, "draft": 2} | POL0012 POL0097 POL0148 POL0250 POL0267 |
| Leave and attendance support | Holiday calendar | 10 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 5} | POL0046 POL0114 POL0131 POL0182 POL0216 POL0284 POL0301 POL0352 POL0369 POL0403 |
| Leave and attendance support | Leave application | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 1} | POL0029 POL0063 POL0335 POL0386 POL0437 |
| Leave and attendance support | Leave balance query | 6 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 3} | POL0080 POL0165 POL0199 POL0233 POL0318 POL0420 |
| Network and connectivity | Bandwidth complaints | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 1} | POL0005 POL0022 POL0090 POL0124 POL0345 POL0430 |
| Network and connectivity | LAN issues | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 3} | POL0039 POL0107 POL0192 POL0277 POL0294 POL0328 POL0396 |
| Network and connectivity | VPN access | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 4, "draft": 2} | POL0056 POL0141 POL0175 POL0243 POL0362 POL0379 |
| Network and connectivity | Wi-Fi connectivity | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 6, "draft": 2} | POL0073 POL0158 POL0209 POL0226 POL0260 POL0311 POL0413 POL0447 |
| Onboarding and offboarding | Access deprovisioning | 13 | prerequisites, escalation_conditions, priority, step_count | {"draft": 8, "pending_review": 5} | POL0044 POL0061 POL0095 POL0129 POL0197 POL0214 POL0248 POL0265 POL0316 POL0384 POL0401 POL0418 POL0435 |
| Onboarding and offboarding | Exit checklist | 6 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 1} | POL0010 POL0027 POL0078 POL0112 POL0231 POL0333 |
| Onboarding and offboarding | New hire setup | 4 | prerequisites, escalation_conditions, priority, step_count | {"draft": 2, "pending_review": 2} | POL0163 POL0282 POL0299 POL0350 |
| Onboarding and offboarding | Welcome kit | 3 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 2, "draft": 1} | POL0146 POL0180 POL0367 |
| Password and account access | Account lockout | 4 | prerequisites, escalation_conditions, priority, step_count | {"draft": 2, "pending_review": 2} | POL0071 POL0173 POL0343 POL0411 |
| Password and account access | MFA setup | 11 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 6, "draft": 5} | POL0020 POL0088 POL0105 POL0139 POL0156 POL0207 POL0224 POL0258 POL0360 POL0377 POL0428 |
| Password and account access | Password reset | 7 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 4, "draft": 3} | POL0003 POL0054 POL0190 POL0241 POL0275 POL0326 POL0394 |
| Password and account access | SSO issues | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 2} | POL0037 POL0122 POL0292 POL0309 POL0445 |
| Remote work | Hybrid schedule | 6 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 2} | POL0147 POL0181 POL0198 POL0232 POL0419 POL0436 |
| Remote work | Remote equipment request | 5 | prerequisites, escalation_conditions, priority, step_count | {"draft": 3, "pending_review": 2} | POL0028 POL0062 POL0249 POL0266 POL0402 |
| Remote work | Time zone guidelines | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 4, "draft": 4} | POL0045 POL0096 POL0130 POL0215 POL0283 POL0300 POL0368 POL0385 |
| Remote work | WFH policy | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 3} | POL0011 POL0079 POL0113 POL0164 POL0317 POL0334 POL0351 |
| Software installation | Application troubleshooting | 4 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 3, "draft": 1} | POL0223 POL0274 POL0325 POL0376 |
| Software installation | Licensed software request | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 3} | POL0070 POL0104 POL0138 POL0172 POL0291 POL0393 POL0427 POL0444 |
| Software installation | OS upgrade | 7 | prerequisites, escalation_conditions, priority, step_count | {"draft": 4, "pending_review": 3} | POL0036 POL0155 POL0189 POL0240 POL0257 POL0308 POL0359 |
| Software installation | Software removal | 8 | prerequisites, escalation_conditions, priority, step_count | {"pending_review": 5, "draft": 3} | POL0002 POL0019 POL0053 POL0087 POL0121 POL0206 POL0342 POL0410 |

## 4. Repeated titles (all classed SAME_TITLE_DIFFERENT_REQUIREMENTS unless stated)

| Title | Class | Policy IDs |
|---|---|---|
| ac/lighting issue — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0015 POL0100 |
| access deprovisioning policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0095 POL0265 |
| asset issuance — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0196 POL0366 POL0383 |
| bandwidth complaints policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0005 POL0124 |
| calendar sharing — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0089 POL0395 |
| cloud storage access — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0075 POL0347 |
| consent management policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0033 POL0067 POL0135 |
| data retention query policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0084 POL0186 POL0339 |
| device compromise — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0278 POL0346 |
| guide: configure asset return | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0009 POL0026 |
| guide: request data breach report | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0068 POL0102 |
| guide: troubleshoot asset issuance | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0145 POL0247 |
| guide: update invoice query | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0031 POL0371 |
| holiday calendar policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0131 POL0284 POL0369 |
| how to set up os upgrade | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0308 POL0359 |
| laptop repair policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0120 POL0137 |
| leave balance query policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0080 POL0318 |
| licensed software request policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0291 POL0427 |
| mailbox setup — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0038 POL0174 |
| mfa setup policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0156 POL0428 |
| new hire setup — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0299 POL0350 |
| os upgrade — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0036 POL0257 |
| parking access — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0049 POL0083 |
| payslip query — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0064 POL0251 |
| peripheral issues policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0069 POL0324 |
| policy clarification — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0234 POL0336 POL0370 |
| requesting access deprovisioning | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0197 POL0248 POL0401 |
| requesting application troubleshooting | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0223 POL0376 |
| requesting asset return | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0128 POL0298 |
| requesting attendance correction | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0012 POL0267 |
| requesting bandwidth complaints | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0345 POL0430 |
| requesting data breach report | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0136 POL0442 |
| requesting grievance redressal | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0030 POL0149 |
| requesting hybrid schedule | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0181 POL0419 POL0436 |
| requesting malware suspected | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0091 POL0159 |
| requesting mfa setup | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0139 POL0224 |
| requesting shared drive permissions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0093 POL0297 |
| requesting storage quota | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0041 POL0058 POL0313 |
| requesting vendor onboarding | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0065 POL0252 |
| requesting wfh policy | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0079 POL0113 POL0317 |
| requesting wi-fi connectivity | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0209 POL0413 POL0447 |
| requesting workplace incident | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0051 POL0119 |
| resolving common ac/lighting issue problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0185 POL0304 POL0406 |
| resolving common access deprovisioning problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0061 POL0129 POL0316 |
| resolving common asset issuance problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0060 POL0349 |
| resolving common cloud backup problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0092 POL0279 |
| resolving common data breach report problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0255 POL0391 |
| resolving common grievance redressal problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0132 POL0438 |
| resolving common holiday calendar problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0046 POL0301 POL0403 |
| resolving common lan issues problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0107 POL0328 |
| resolving common leave balance query problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0165 POL0199 |
| resolving common monitor setup problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0222 POL0392 |
| resolving common password reset problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0054 POL0275 POL0326 |
| resolving common role-based access problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0161 POL0229 |
| resolving common spam filtering problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0327 POL0412 |
| resolving common time zone guidelines problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0045 POL0283 POL0300 POL0368 |
| resolving common workplace incident problems | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0085 POL0153 |
| security awareness — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0414 POL0448 |
| software removal policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0002 POL0053 POL0087 |
| software removal — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0019 POL0121 |
| spam filtering — frequently asked questions | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0259 POL0293 POL0344 |
| steps to report data retention query | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0237 POL0356 |
| troubleshooting access deprovisioning issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0384 POL0418 POL0435 |
| troubleshooting battery replacement issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0154 POL0290 POL0358 |
| troubleshooting calendar sharing issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0429 POL0446 |
| troubleshooting mailbox setup issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0157 POL0208 POL0361 |
| troubleshooting mfa setup issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0105 POL0207 POL0360 POL0377 |
| troubleshooting monitor setup issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0018 POL0086 |
| troubleshooting parking access issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0270 POL0321 |
| troubleshooting reimbursement claims issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0082 POL0303 |
| troubleshooting seating request issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0151 POL0423 |
| troubleshooting security awareness issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0142 POL0363 |
| troubleshooting security incident issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0204 POL0306 |
| troubleshooting shared drive permissions issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0008 POL0280 POL0382 |
| troubleshooting sso issues issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0292 POL0445 |
| troubleshooting time zone guidelines issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0130 POL0385 |
| troubleshooting wi-fi connectivity issues | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0073 POL0226 |
| vendor onboarding policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0048 POL0150 |
| wfh policy policy overview | SAME_TITLE_DIFFERENT_REQUIREMENTS | POL0164 POL0351 |

## 5. Near-duplicate pairs (first 40 of 171)

| A | B | cosine |
|---|---|---:|
| POL0002 | POL0053 | 0.923 |
| POL0005 | POL0124 | 0.913 |
| POL0005 | POL0430 | 0.921 |
| POL0007 | POL0279 | 0.914 |
| POL0008 | POL0280 | 0.931 |
| POL0008 | POL0382 | 0.934 |
| POL0009 | POL0026 | 0.96 |
| POL0012 | POL0148 | 0.942 |
| POL0013 | POL0302 | 0.905 |
| POL0015 | POL0100 | 0.936 |
| POL0015 | POL0406 | 0.924 |
| POL0019 | POL0121 | 0.903 |
| POL0025 | POL0093 | 0.928 |
| POL0030 | POL0149 | 0.91 |
| POL0031 | POL0371 | 0.976 |
| POL0033 | POL0067 | 0.984 |
| POL0035 | POL0273 | 0.91 |
| POL0035 | POL0324 | 0.928 |
| POL0036 | POL0257 | 0.911 |
| POL0037 | POL0445 | 0.908 |
| POL0038 | POL0174 | 0.973 |
| POL0039 | POL0294 | 0.947 |
| POL0041 | POL0058 | 0.907 |
| POL0041 | POL0449 | 0.937 |
| POL0045 | POL0283 | 0.935 |
| POL0045 | POL0300 | 0.935 |
| POL0045 | POL0368 | 0.93 |
| POL0046 | POL0301 | 0.965 |
| POL0046 | POL0403 | 0.925 |
| POL0050 | POL0373 | 0.921 |
| POL0051 | POL0119 | 0.904 |
| POL0052 | POL0443 | 0.941 |
| POL0054 | POL0275 | 0.903 |
| POL0055 | POL0140 | 0.951 |
| POL0056 | POL0175 | 0.934 |
| POL0056 | POL0243 | 0.921 |
| POL0059 | POL0229 | 0.921 |
| POL0064 | POL0251 | 0.924 |
| POL0065 | POL0116 | 0.92 |
| POL0065 | POL0184 | 0.902 |

## 6. How a reviewer resolves a group

1. Open `reports/kb/scenario_groups.csv`; compare members (requirements differ in the listed fields).
2. Approve/publish exactly one member via the existing review flow, or reconcile into a new version of one.
3. Close the group's flags: `python -m scripts.kb_quality resolve-group --group "<group_key>" --reviewer ADM0001 --note "…"`.
4. For a true exact duplicate: `link-duplicate --duplicate POLxxxx --canonical POLyyyy --reviewer ADM0001 --reason "…"` (refused unless content is identical; `revert-duplicate` undoes it).
