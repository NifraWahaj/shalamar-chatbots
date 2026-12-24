# User manual

For Shalamar staff using the staff portal. Every chatbot on the shared WhatsApp number uses the same
portal; today that is the Paediatrics chatbot, so the clinical parts below are about it. The portal
also has **Help** (in the account menu, top right) and a **?** on each page.

## 1. What the Paediatrics chatbot does

Families message the chatbot on WhatsApp about a sick child aged
**2 months to 5 years**. It asks the questions of the **Pakistan IMNCI Chart Booklet (2019)**
one at a time, in English or Urdu, with voice notes, pictures and short clips, and gives one of
three results:

| Result | The family is told |
|---|---|
| Emergency (red) | Go to Shalamar emergency now, or call 1122. Staff are alerted. |
| Clinic visit today (yellow) | Bring the child to Shalamar OPD today. |
| Home care (green) | Care at home, the signs that mean come back, and a check-in within 72 hours. |

**It triages; it does not diagnose, and it does not replace a doctor or an emergency service.** It relies on what the
parent reports, so examine every child who comes in, whatever the result. It never gives a condition name, medicine or dose, except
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

- Sign in with the username and password from IT. Five wrong passwords lock the account for
  15 minutes; a System Administrator can unlock it sooner by setting a new password.
- Sign out on shared computers. Every action is recorded in the Audit Log under your name.
- The coloured status indicator in the account menu shows whether the system is working.
- If a child is seriously ill, do not wait for the chatbot: phone the family (042-111 205 205).

## 3. Roles

| Role | Can |
|---|---|
| System Administrator | Staff accounts, roles, chatbot availability, system alerts, Audit Log, deleting a family's records; no cases |
| Programme Lead | Everything a Doctor can, and: pause their own chatbots, send announcements, withdraw a family from the study, download the study's case data, read the Audit Log with their own patients' details |
| Doctor | View and act on cases, enter their own triage, medicine follow-up, receive alerts |
| Registration Officer | Register families, issue codes, correct phone numbers; no cases |
| Viewer | View cases (read only) |

A job title sets the starting roles: a Head of Department starts as a Programme Lead, a House Officer as a
Doctor. Administrators can change them, or add a role, in **Roles and permissions**.

**Programmes.** Each chatbot is a programme, and every account is given at least one. You see only the
cases, alerts and patients of your programmes. System Administrators work in every programme. Your roles are the
same in all your programmes.

## 4. Registering a family

1. **Patient Registry → Register a family.** Enter the mobile number the family uses on WhatsApp
   and whose it is. If the number is already registered, press **Open it** instead.
2. If you register for more than one chatbot, tick each one the family needs. **Read each one's
   sentence to the family** and tick **The family agreed**: every chatbot needs its own tick, and
   the Audit Log records who ticked it.
3. Fill in the details each chatbot asks for: for the Paediatrics chatbot, each child's name, date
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
   whatever they send, an emergency included.
   When the parent sends the code, the chatbot first asks which language they want (English or
   Urdu). If a family is stuck in a language they cannot read, use the number's **⋮ → Change
   chatbot language**.

In the Paediatrics chatbot, in that language only, it then asks for their consent in one short message
(a research study; their answers saved for Shalamar doctors and used without names; their choice;
they can stop at any time by contacting Shalamar). After they agree,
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
   **Take case** and **Mark case reviewed** to keep track.
2. Open a case: **Conversation** shows every question and answer; **Path** shows the route and
   the booklet rule behind the result.
3. **Take case** so others see you have it; **Mark case reviewed** when done.
4. To talk to the family yourself: **Stop chatbot** (with a ready message), then message them.
   **While it is stopped, an emergency they write gets only that same reply, and staff get no emergency alert.** If the family uses more than one chatbot, choose
   to stop only this one or all of them; you can stop only those you work in.
5. **Check in now** sends a waiting check-in early.
6. **Medicine follow-up**: add a medicine you prescribed; the family gets dose reminders exactly
   as you wrote them. The chatbot does not check the name, the dose or clashes with other medicines, so
   read the entry again before you save it. The family can also stop the reminders themselves; the Audit Log records
   "Family stopped the medicine reminders".
7. **After seeing the child, Record clinician triage**: your own triage (Emergency / Clinic today
   / Home care), the **outcome** (Admitted / Treated and sent home / Referred elsewhere) and your
   findings. **Do this for every child seen**: it is how the chatbot is compared with doctors.
   Do not write names in the findings.
8. A check filed under the wrong child can be moved to the right child in the same family.
9. **Withdraw from study**: only when the family has asked Shalamar to stop taking part. Open one of
   their cases, press **⋮**, **Withdraw from study**, then **Withdraw**. It covers every number of that family,
   for that chatbot only, and is recorded in the Audit Log. The case then shows "Withdrawn from the
   study" and the date. [What it stops and keeps](#withdrawing-from-the-study).

**Case numbers.** Every check has its own number, such as P-0001 (P for the Paediatrics chatbot). It is
never used again. Use it when talking to colleagues about a case.

**More than one programme.** If you work in several, each case shows its programme, and the list's
filters can show just one.

## 6. Programme Leads: announcements, pausing and the study

**Hospital announcements**: add a heading if you want one and write the message. With more than one
chatbot, choose who receives it: all families, or the families of a chatbot you work in. Only staff
who work in every chatbot can send to all families.
WhatsApp only allows a free message within 24 hours of a family's last message; the others are
listed as not sent.

**Chatbot availability** (account menu): pause a chatbot you work in for every family, and turn it back on.
Before an update, the server pauses all of them itself: the page then says "Families in the middle of a
check can finish it". Leave it on; it ends with the update.

**Withdraw from study**: in a case's ⋮ menu, when a family asks to stop taking part.

**Study data** (Triage Cases, above the conversations) downloads one row per check: a study code instead of the child,
age, language, whether finished and how long, the chatbot's result, the doctor's triage and
outcome, the check-in, and every answer. No names, phone numbers, MR numbers or dates.

## 7. System Administrators

| Page | Use |
|---|---|
| Staff Accounts | Create, change and disable accounts; tick the programmes each person works in |
| Roles and permissions | Who can do what |
| Chatbot availability | Pause the chatbot for everyone (e.g. maintenance), or one of them if there are several; families who write are told it is not available and what to do in an emergency, and nothing else |
| Audit Log | Who did what, when, and to which case. System Administrators see a case number and a family reference; patients' names, numbers and notes are hidden. **Export (CSV)** downloads what you see |
| Patient Registry → a family → Remove family | Delete a family's records on request (a safety copy is taken first and deleted after 14 days) |

## 8. Data and privacy

- Kept on Shalamar's server only: families' numbers and language, children's name, date of
  birth and MR number, every check, message, check-in and medicine reminder, doctors' triage,
  staff accounts, and the Audit Log.
- Not kept: photos or files from families, location, payment details.
- Leaves the server only as: WhatsApp messages (through Meta), the codes API to Shalamar's own
  systems, and the de-identified case data.
- Every case opened and every action is in the Audit Log.
- The Audit Log keeps IDs only: no phone numbers, names, MR numbers, parents' words, medicines or
  notes. The page looks them up for staff who may see them (Programme Leads, for their own
  programmes) and shows everyone else a case number and a family reference. What an entry said about a family is kept with
  that family and deleted with it, and a removed family shows as "Removed family".
- Records are never deleted because of their age: they stay until staff remove the family.
- System Administrators see families' names and numbers in the Patient Registry, because they delete
  records there.

## 9. Things that are not obvious

### Alerts

- **Alerts appear only in the staff portal**, never as a call, SMS or WhatsApp message to staff. A new one makes a sound while
  the portal is open. The computer can show it too: press **Desktop alerts on** under the bell.
- **If nobody has the portal open, an emergency alert waits unseen.** Keep it open on a staffed computer, with
  a named person watching on each shift.

### Who gets an answer in an emergency

| The family... | An emergency they type |
|---|---|
| has sent a code that was accepted | Emergency reply, and staff get an alert |
| has not agreed to the study, said no, or was withdrawn | Emergency reply and alert |
| is talking with a doctor | Emergency reply and alert |
| is one the chatbot was stopped for, or writes while it is paused | **Only told it is not available, to call Shalamar, and in an emergency to go there or call 1122. No emergency alert** |
| was let in before, and is waiting on a **replacement** code | **Only "Please send your Shalamar code." No alert** |
| is registered but has **never** sent a code | **Only "Please send your Shalamar code." No alert** |
| has had access switched off, or is not registered | **Only told the chatbot is for registered patients, with Shalamar's phone number. No alert** |

**So tell every parent at registration: the chatbot cannot help until the code is sent.** Ask them to
send it before they leave the desk.

- **The chatbot reads words, not meaning.** It can miss an emergency written in a way it does not know,
  and it can take "she was unconscious last year" for one. Never tell a family that it detects
  emergencies.
- **When a family writes while the chatbot is stopped or paused, staff get one ordinary alert**, not an
  emergency one, and not again for later messages. Read what they write, or phone them. Only the button
  that reports a reaction to a medicine still raises an urgent alert.
- **An emergency sent as a voice note, photo or video is not understood.** The family is asked to type,
  and told to go to Shalamar emergency or call 1122 if the child is very unwell. Staff get no alert.

### Codes

- **A new code cancels that child's old one at once.** If it was the only code the family had sent,
  they are shut out until they send the new one, even in the middle of a check. An emergency they
  write meanwhile gets only the code reply. Give one only when it is needed, and ask the parent to send it straight away.
- **Adding another child does not shut the family out.** The new child cannot be checked until that
  child's own code is sent; if the parent writes about them first, the chatbot asks for it.
- **A code works only from the number it was given for.**
- **After 5 wrong codes the number is locked for 15 minutes.** Even the right code is refused until then.

### Changing or switching off a number

- **Correcting a family's number moves everything to the new number.** If a code was already accepted,
  the new number works at once. A code still waiting stops working: give a new one. Check the new number
  carefully: whoever has it can use the chatbot for that child.
- **Switching a number off stops everything, emergencies included.** Switching it on again needs no new
  code.

### Withdrawing from the study

- **Withdrawing does not delete anything.** The chatbot's messages, check-ins and reminders stop, and the family is left out of
  the study export, but what they said before is kept. To delete it, use Remove family.
- **Staff cannot undo a withdrawal.** If the family writes again, the chatbot asks for their consent
  again. If they agree, their earlier checks go back into the study export too; if they say no, they stay out.
- **A family that says no is asked nothing**, and is told to call Shalamar if the child is unwell.

### Talking to a family yourself

- **After a doctor writes, the chatbot stays quiet for 15 minutes**, except for emergencies. Press
  **End chat** to finish sooner.
- **What a doctor types is sent as it is, not translated.** Write in the language the family reads.
- Families see "Shalamar Hospital", never the doctor's name.

### Messages that do not arrive

- **WhatsApp allows a free message only within 24 hours of the family's last one.** After that, a check-in goes only
  if Meta has approved a template for it; if it cannot be sent, staff get an alert. Medicine reminders and doctors' messages
  do not go at all. Phone the family.
- **When WhatsApp reports that a message did not arrive, staff get an alert to phone the family**, for medicine
  reminders too. Do not count on it: while a phone is off or has no internet, WhatsApp keeps trying and
  nobody is told.
- **A medicine reminder due while the chatbot is stopped or paused is skipped.** It is not
  sent later and there is no alert, so tell the family about that dose.

### Voice notes

- **Every message is also read aloud** if there is a recording of it, in the family's language. A family
  can write "voice off" or "voice on" (آواز بند, آواز آن) at any time.
- Names, dates and numbers are not spoken: the note says "your child", or "written in this message".
- What a doctor types is never read aloud.

### When a chatbot cannot answer

- The family is told that the chatbot is not available, whom to call, and what to do in an emergency.
- **Staff get an alert to phone them:** "The chatbot could not answer a family's message", or that it
  took too long. The case is linked if there is one.
- **"... chatbot is switched off: it does not fit the platform"** means that chatbot did not start. The
  others still work. Tell IT.

### Language and children

- **Some things reach Urdu families in English:** the medicine as the doctor wrote it, and any line
  whose Urdu is not agreed yet.
- **Families cannot add a child themselves.** Only Shalamar staff can.

### If the server stops suddenly

- **"Backups are not working: contact IT"** goes to System Administrators when a backup failed or is late.
  The chatbots carry on. Until it is fixed, a broken server could lose the newest records.
- A message that had arrived but had no answer yet is **not** answered later. When the service starts
  again, the family is told that the chatbot was not available and what to do in an emergency, and staff
  get an alert to phone them.
- An answer that was ready but not sent **is** sent when the service starts again, and staff get the alert
  "The service stopped before a reply was sent". After a stop of more than 24 hours it is not sent,
  and the alert asks staff to phone.
