# User manual

For Shalamar staff using the paediatric triage chatbot. The staff portal also has **Help** (in
the account menu, top right) and a **?** on each page.

## 1. What the chatbot does

Families message the chatbot on WhatsApp about a sick child aged
**2 months to 5 years**. It asks the questions of the **Pakistan IMNCI Chart Booklet (2019)**
one at a time, in English or Urdu, with voice notes, pictures and short clips, and gives one of
three results:

| Result | The family is told |
|---|---|
| Emergency (red) | Go to Shalamar emergency now, or call 1122. Staff are alerted. |
| Clinic visit today (yellow) | Bring the child to Shalamar OPD today. |
| Home care (green) | Care at home, the signs that mean come back, and a check-in within 72 hours. |

**It triages; it does not diagnose.** It never gives a condition name, medicine or dose, except
a medicine a Shalamar doctor prescribed, repeated as the doctor wrote it.

### How it decides

- Fixed rules from the booklet (`knowledge/imci_rules.yaml`); no AI decides any result.
- The four danger signs are asked of every child, then the questions for each symptom the child
  has (cough, diarrhoea, fever, ear), then nutrition and anaemia.
- The most urgent finding wins.
- **Safety rules:** any danger sign, or "not sure" about one, gives Emergency at once. "Not
  sure" on any other sign also gives Emergency if a "yes" would (for example, a stiff neck); where
  there is a picture or video, the question is asked once more with it first. Emergency words in any
  message ("not breathing", "fitting"), an injury, burn, bite or poisoning, a baby under 2 months,
  and "something else worrying you" also go to Emergency.

### Where it differs from the booklet

| Booklet | Chatbot |
|---|---|
| A health worker examines | The parent looks, guided by an instruction and a picture or clip |
| Malaria risk by area | Lahore treated as high risk: fever without a severe sign → clinic today |
| Cough > 14 days / recurrent wheeze: non-urgent referral | Clinic visit today |
| Follow-up at 3–30 days | Check-in within 72 hours; later check-ups told to the family |
| Treatment (antibiotics, ORS plans, zinc) | Not given (triage only) |
| Weight, MUAC, pulse oximetry | Not done |

## 2. Signing in

- Sign in with the username and password from IT. Five wrong passwords lock the account for a
  while.
- Sign out on shared computers. Every action is recorded in the Audit Log under your name.
- The coloured dot in the account menu shows whether the system is working.
- If a child is seriously ill, do not wait for the chatbot: phone the family (042-111 205 205).

## 3. Roles

| Role | Can |
|---|---|
| Doctor | View and act on cases, enter their own triage, medicine follow-up, receive alerts |
| Viewer | View cases and daily figures (read only) |
| Front desk | Register families, issue codes; no clinical records |
| Communications | Send hospital announcements; no clinical records |
| System administrator | Staff accounts, roles, chatbot availability, Audit Log, exports; no clinical records |

A job title sets the starting roles; administrators change them in **Roles and permissions**.

## 4. Front desk: registering a family

1. **Patient Registry → Register a family.** Enter the mobile number the family uses on WhatsApp
   and whose it is. If the number is already registered, press **Open it** instead.
2. If you register for more than one chatbot, tick each one the family needs. **Read each one's
   sentence to the family** and tick **The family agreed**: every chatbot needs its own tick, and
   the Audit Log records who ticked it.
3. Fill in the details each chatbot asks for: for the children's chatbot, each child's name, date
   of birth and MR number.
4. **Register and issue code.** Each code is shown **once**, with a QR code. Read it out, let the
   family scan it, or **Print slip**. They send it on WhatsApp from that number; it works once,
   within 24 hours.
5. **Finding a family.** The page opens on families with a code waiting or expired and those
   registered today. For anyone else, search by number, name or MR (at least three characters).
   You see only the people of the chatbots you work in.
6. **Click a family** to open it. Lost or expired code: **New code**. Wrong details: correct them
   there. More children: **Add child**.
7. Until the parent sends the code, the chatbot replies only "Please send your Shalamar code",
   whatever they send, an emergency included. When the parent sends the code, the chatbot first asks which language they want (English or Urdu). If a family is stuck in
   a language they cannot read, use the number's **⋮ → Change chatbot language**.

In the children's chatbot, in that language only, it then asks for their consent in one short message (a research study;
their answers saved for Shalamar doctors and used without names; their choice). After they agree,
one more message says the chatbot does not diagnose or replace a doctor. A family that does not
agree is asked nothing.

Messages staff send from a case reach the family as **"Shalamar Hospital"**, never with the staff
member's name (staff still see who sent what on the case and in the audit log). After messaging a
family, press **End chat** so the chatbot answers them again; otherwise it stays quiet for 15
minutes.

### Special cases

- **The number uses another Shalamar chatbot.** The page says only that, never which one or who is
  on it. Check the number is right, then carry on.
- **Adding a second chatbot to a family.** Open the family and press **Add**. If the same person is
  already registered in another of your chatbots, **Copy details** fills in the form. The chatbot
  they already use is not interrupted.
- **Stopping one chatbot.** **Stop** beside its name. The family can no longer use it and any unused
  code stops working at once; their records are kept. **Turn on with a new code** brings it back. A
  number's only chatbot cannot be stopped: switch the number off instead.
- **Switch off, the chatbot language and Correct this number** affect every chatbot on the number.
- **Some codes were given and one failed.** What was saved stays saved. Press **Try the rest again**.
- **Opening a family is recorded** in the Audit Log.

## 5. Doctors: working with cases

1. **Triage Cases** lists what needs attention first: emergencies, families who cannot get to
   hospital, check-ins that are worse. An emergency stays on that list for 6 hours after its
   result, then moves to the full list whether or not anyone has taken or reviewed it; use
   **Take this case** and **Reviewed** to keep track.
2. Open a case: **Conversation** shows every question and answer; **Path** shows the route and
   the booklet rule behind the result.
3. **Take this case** so others see you have it; **Reviewed** when done.
4. To talk to the family yourself: **Stop chatbot** (with a ready message), then message them.
   Emergencies are still answered while it is stopped.
5. **Check in now** sends a waiting check-in early.
6. **Medicine follow-up**: add a medicine you prescribed; the family gets dose reminders exactly
   as you wrote them. The family can also stop the reminders themselves; the Audit Log records
   "Family stopped the medicine reminders".
7. **After seeing the child, Record clinician triage**: your own triage (Emergency / Clinic today
   / Home care), the **outcome** (Admitted / Treated and sent home / Referred elsewhere) and your
   findings. **Do this for every child seen**: it is how the chatbot is compared with doctors.
   Do not write names in the findings.
8. A check filed under the wrong child can be moved to the right child in the same family.

## 6. Communications: announcements

**Hospital announcements**: choose the type, write the message, choose who receives it.
WhatsApp only allows a free message within 24 hours of a family's last message; the others are
listed as not sent.

## 7. System administrators

| Page | Use |
|---|---|
| Staff Accounts | Create, change and disable accounts |
| Roles and permissions | Who can do what |
| Chatbot availability | Pause the chatbot for everyone (e.g. maintenance); families who have sent their code are told, and their emergencies still answered |
| Audit Log | Who did what and when; **Export** → Audit log (CSV), or Case data, de-identified (CSV) |
| Patient Registry → a family → Remove family | Delete a family's records on request (a safety copy is taken first and deleted after 14 days) |

**Case data, de-identified** downloads one row per check: a study code instead of the child,
age, language, whether finished and how long, the chatbot's result, the doctor's triage and
outcome, the check-in, and every answer. No names, phone numbers, MR numbers or dates.

## 8. Data and privacy

- Kept on Shalamar's server only: families' numbers and language, children's name, date of
  birth and MR number, every check, message, check-in and medicine reminder, doctors' triage,
  staff accounts, and the Audit Log.
- Not kept: photos or files from families, location, payment details.
- Leaves the server only as: WhatsApp messages (through Meta), the codes API to Shalamar's own
  systems, and the de-identified case data.
- Every case opened and every action is in the Audit Log.
- The Audit Log keeps IDs only: no phone numbers, names, MR numbers, parents' words, medicines or
  notes. The page shows them by looking them up; what an entry said about a family is kept with
  that family and deleted with it, and a removed family shows as "Removed family".
