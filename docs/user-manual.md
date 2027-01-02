# User manual

This manual is for Shalamar staff who use the staff portal. All chatbots on the shared WhatsApp number
use the same portal. At present there is one chatbot, Paediatrics, and the clinical sections describe
it. Further guidance is available in the portal under **Help** in the account menu (top right) and
under **?** on each page.

## 1. The Paediatrics chatbot

A family sends a WhatsApp message about a sick child aged **2 months to 5 years**. The chatbot asks the
questions of the **Pakistan IMNCI Chart Booklet (2019)** one at a time, in English, Urdu or Punjabi, with voice
notes, pictures and short clips. It then gives one of three results:

| Result | Advice to the family |
|---|---|
| Emergency (red) | Go to Shalamar emergency now, or call 1122. Staff are alerted. |
| Clinic visit today (yellow) | Bring the child to Shalamar OPD today. |
| Home care (green) | Care for the child at home, with the signs that require a return and a check-in within 72 hours. |

**Vaccines.** Before a Clinic visit today or Home care result, the chatbot asks once whether the child has had the vaccines due for their age under the national schedule. The answer does not change the result. The case shows "vaccines up to date", "vaccines behind" or "vaccines not sure". A family whose child is behind is asked to bring the vaccination card to Shalamar. The chatbot keeps no vaccine record over time and sends no vaccine reminders.

**Warning:** The chatbot performs triage. It does not diagnose, and it does not replace a doctor or an
emergency service. The result depends on what the parent reports, so every child who attends must be
examined, whatever the result.

The chatbot never names a condition, a medicine or a dose. The only exception is a medicine prescribed
by a Shalamar doctor, which is repeated exactly as the doctor entered it.

### Decision rules

- Every result follows fixed rules taken from the booklet. No result is
  decided by artificial intelligence.
- The four danger signs are asked about for every child. The questions for each symptom that the child
  has (cough, diarrhoea, fever, ear problem) follow, and then the questions on nutrition and anaemia.
- The temperature is asked before the fever question. A reading of 99.5 °F or above counts as fever. After a
  lower reading, or if it was not measured, the parent is asked whether the child has had a fever during this
  illness or feels hot to touch.
- The danger sign "vomits everything" is asked about the last 6 hours. With diarrhoea, the parent is also asked
  whether the child has vomited at all in the last 6 hours. This is recorded for the doctor and does not
  change the result.
- The most urgent finding determines the result.
- Any danger sign, or the answer "not sure" to a danger sign, gives Emergency immediately.
- The answer "not sure" to any other sign also gives Emergency if "yes" would do so, for example for a
  stiff neck. Where a picture or video exists, the question is first repeated once with it.
- The following also give Emergency: emergency words in any message ("not breathing", "fainted"); an
  injury, burn, bite or poisoning written at any point; a baby under 2 months; and the answer "something else worrying you".

### Differences from the booklet

| Booklet | Chatbot |
|---|---|
| A health worker examines the child | The parent observes the child, guided by an instruction and a picture or clip |
| "Does the child vomit everything?", with no time limit | Asked about the last 6 hours |
| Malaria risk depends on the area | Lahore is treated as high risk: fever without a severe sign gives a clinic visit today |
| Cough for more than 14 days, or recurrent wheeze: non-urgent referral | Clinic visit today |
| Follow-up after 3 to 30 days | Check-in within 72 hours; the family is told about later check-ups |
| Treatment (antibiotics, ORS plans, zinc) | Not given (triage only) |
| Weight, MUAC and pulse oximetry | Not measured |

## 2. Signing in

- Sign in with the username and password provided by IT. Five incorrect passwords lock the account for
  15 minutes. A System Administrator can unlock it earlier by setting a new password.
- Sign out after using a shared computer. The Audit Log records every action under the name of the
  account.
- The coloured status indicator in the account menu shows whether the system is working.
- With several chatbots, System status says how many are working and names only those that are paused or not
  working.

**Warning:** If a child is seriously ill, do not wait for the chatbot. Phone the family. Shalamar's
number is 042-111 205 205.

## 3. Roles

| Role | Permissions |
|---|---|
| System Administrator | Manage staff accounts, roles, chatbot availability and system alerts; read the Audit Log; register families and delete a family's records. No access to cases |
| Programme Lead | All permissions of a Doctor. Also: pause the chatbots of their own programmes, send announcements, withdraw a family from the study, and read the Audit Log |
| Doctor | View and act on cases, manage medicine follow-up, receive alerts |
| Study Assessor | Record and edit their own clinician assessments on **Clinician Assessment**, without seeing the chatbot's result. No access to cases, alerts or the Audit Log |
| Registration Officer | Register families, issue codes, correct phone numbers. No access to cases |
| Viewer | View cases (read only) |

The job title sets the starting roles. For example, a Head of Department starts as a Programme Lead and
a House Officer starts as a Doctor. A Study Assessor starts with the Study Assessor role only. Administrators can change these roles, or add a role, in **Roles and
permissions**.

**Blind triage: one person, one job.** Shalamar's IRB requires the doctor to assess each child "without
access to the chatbot's recommendation" (letter SMDC-IRB/OL/458-2026, 29 December 2026). So a Study
Assessor can never also hold a role that shows the chatbot's result: Doctor, Programme Lead or Viewer
(anything with View Cases, Clinical Alerts or the Audit Log). The Staff Accounts and
Roles and permissions pages refuse that combination, and the server refuses such an account on **Clinician
Assessment** even if the database was changed by hand.

This means **two different people on every shift during the study**:

- a **Study Assessor**, who examines the child and records their triage, and
- a **Doctor** (or Programme Lead), who watches the cases and the red alerts and acts on them.

A doctor who is on call for red alerts cannot be the Study Assessor in the same period. If someone needs to
change from one job to the other, an administrator changes their roles; their earlier entries stay as they
were. Emergencies are never held back by this: red alerts and the family's "go to Emergency now" message
work as before.

**Programmes.** Each chatbot is a programme, and every account belongs to at least one. An account shows
only the cases, alerts and patients of its own programmes, and its roles are the same in all of them.
System Administrators work in every programme.

## 4. Registering a family

1. Open **Patient Registry** and select **Register a family**. Enter the mobile number that the family
   uses on WhatsApp and state whose number it is. If the number is already registered, select **Open it**
   instead.
2. If several chatbots are offered, tick each one that the family needs. **Read the text for each
   chatbot to the family**, in their language, then tick **The family agreed to use the chatbot**. Each
   chatbot requires its own tick, and the Audit Log records who ticked it. The Paediatrics chatbot has the
   study's sheet in English, Urdu and Punjabi: select the tab for the family's language. The question to ask
   after it is shown in all three languages. If the family also agrees to take part in the study, tick **The
   family also agreed to the study (optional)**. Registration does not need it. The Audit Log records the
   answer, but the answer the family gives on WhatsApp is the one kept for the study.
3. Enter the details that each chatbot requires. The Paediatrics chatbot requires the name and date of
   birth of each child. The MR number is optional: enter it if the child has one.
4. Select **Register and issue code**. Each code is shown **once**, with a QR code. Read the code to the
   family, let them scan it, or select **Print slip**. The slip is in English, with Urdu or Punjabi under
   it: choose the family's language beside **Print slip** first. The family sends the code on WhatsApp from
   the registered number. A code can be used once and expires after 24 hours.

**Warning:** Until the family sends the code, the chatbot answers every message, including an emergency,
only with "Please send your Shalamar code". Ask the family to send the code before they leave the desk.

### After the code is sent

1. The chatbot asks which language the family prefers: English, Urdu or Punjabi. From here, its messages
   are also read aloud as voice notes.
2. The Paediatrics chatbot then asks the family to agree to use it, in one short message in that
   language. The message states that the chatbot only tells them how urgently the child should be seen,
   that it does not diagnose or replace a doctor, and that the answers are saved for Shalamar doctors. If
   the family does not agree, the chatbot asks no questions.
3. If the family agrees, the chatbot asks whether their answers may be used in the study, without names.
   The answer is optional: after yes or no, the check goes on in the same way. Only the checks of a family
   that said yes are part of the study. The answer is kept on the server.

### Finding and correcting a family

- **Finding a family.** The Patient Registry shows how many numbers are registered, then lists under
  "Needs action or registered today" the families whose code is waiting or has expired, and families
  registered today. To find any other family, search by number, name or MR number with at
  least three characters. The page shows only people registered for the chatbots of the staff member's own
  programmes.
- **Changing a record.** Select a family to open it. Select **New code** if a code is lost or has expired,
  and **Add child** to add another child. Incorrect details can be corrected on the same page.
- **Changing the language.** If the family cannot read the language they selected, open the **⋮** menu
  beside the number and select **Change chatbot language**.
- The Audit Log records each time a family is opened.

### Special cases

- **The number is already used for another Shalamar chatbot.** The page states only that this is so. It
  does not show which chatbot or who is registered. Confirm that the number is correct, then continue.
- **Adding a second chatbot to a family.** Open the family and select **Add**. If the same person is
  already registered with another chatbot of the staff member's programmes, **Copy details** completes the
  form. The chatbot already in use is not interrupted.
- **Stopping one chatbot for a family.** Select **Stop** beside the name of the chatbot. The family can
  no longer use it, and any unused code becomes invalid immediately. The records are kept. **Turn on with
  a new code** restores access. The only chatbot of a number cannot be stopped; switch the number off
  instead.
- **Actions that affect every chatbot on a number.** Switching a number off, changing the chatbot
  language and **Correct this number** apply to all chatbots on that number.
- **Some codes were issued and one failed.** Everything already saved is kept. Select **Retry
  unsaved registrations**.

## 5. Working with cases (doctors)

1. **Triage Cases** shows first the cases that need attention: emergencies, families who cannot reach
   the hospital, and check-ins that report a worse condition. An emergency remains in this list for 6
   hours after its result. It then moves to the full list, even if no one has taken or reviewed it,
   unless there is another reason for attention, such as a family who cannot reach the hospital.
2. Open a case. **Why** gives each reason, with a link to its page of the booklet. **Treated
   as possible** lists what the family was not sure about. **Conversation** shows every question and
   answer. **Path** shows the route through the questions to the result.
3. Select **Take case** to show colleagues who is responsible for the case. Select **Mark case reviewed**
   when the review is complete.
4. To write to the family directly, select **Stop chatbot**. It stops at once, and the family is told it
   is not available. You may also send a prepared message. Then write to the family under **Message the
   family**. Select **Resume** to hand the family back to the chatbot. If the family uses several
   chatbots, choose whether to stop only this one or all of them. Only chatbots of the staff member's own
   programmes can be stopped.
5. Select **Check in now** to send a waiting check-in early.
6. Use **Medicine follow-up** to add a prescribed medicine. The family receives dose reminders exactly as
   the medicine was entered. The family can stop the reminders, and the Audit Log then records "Family
   stopped the medicine reminders".
7. The clinician triage is not entered on the case page. The examining doctor (Study Assessor) records it on
   **Clinician Assessment** (below), without seeing the chatbot's result. The case's **Clinical assessment**
   box then shows it, read only, beside the chatbot's result. Nobody can edit it from the case page.
8. If a check was filed under the wrong child, move it to the correct child in the same family.
9. Withdraw a family from the study only when the family has asked Shalamar to stop taking part. Open one
   of their cases, open the **⋮** menu, select **Withdraw from study** and then **Withdraw**. The
   withdrawal covers every number of that family, for that chatbot only, and is recorded in the Audit Log.
   The case then shows "Withdrawn from the study" and the date.
   [Withdrawal from the study](#withdrawal-from-the-study) lists what stops and what is kept.

**Warning:** While a chatbot is stopped, a family that reports an emergency receives only the reply that
the chatbot is not available. Staff receive no emergency alert.

**Warning:** The chatbot does not check the name of a medicine, its dose or its interactions with other
medicines. Read the entry again before saving it.

**Case numbers.** Every check has its own number, such as P-0001, where P stands for the Paediatrics
chatbot. A number is never used again. Use it to identify a case when speaking to colleagues.

**Several programmes.** For staff who work in several programmes, each case shows its programme, and the
filters of the list can show one programme only.

### Clinician Assessment (Study Assessors)

1. Examine the patient first.
2. Open **Clinician Assessment**. Today's patients are listed on the left, with **Pending** (no assessment
   yet) shown first; **Recorded** and **All** show the rest. The page shows who the patient is and when the check
   started, never the chatbot's result.
3. For a patient from another day, search by name, case number (the number alone is enough, for example
   412), MR number or phone number (the last four digits are enough). Results appear as you type.
4. Select the patient. Their details open on the right. Choose the **clinician triage** (Emergency, Seen today or Home care), the
   **outcome at the hospital** if known (Admitted, Treated and sent home, or Referred elsewhere) and enter
   the clinical findings. Do not include patient names. Select **Save assessment**.
5. To change an assessment, select the patient and then **Edit**. Only the doctor who recorded an assessment can edit
   it. Every change, with the earlier triage, is recorded in the Audit Log.

## 6. Announcements, availability and the study (Programme Leads)

**Hospital announcements.** Write the message and, if required, a heading. If there are several chatbots,
select the recipients: all families, or the families of one chatbot of the staff member's own programmes.
Only staff who work in every programme can write to all families. WhatsApp allows a free message only
within 24 hours of a family's last message. Families outside this period are listed as not sent. The
opening line ("Shalamar Hospital notice", and any of the fixed headings) reaches each family in the language
they chose. The message itself is sent as written, so write it in the language the families read.

**Chatbot availability** (account menu). Pause a chatbot of the staff member's own programmes for every
family, and make it available again. Before an update, the server pauses all chatbots automatically and
the page states "Families in the middle of a check can finish it". Do not end this pause: it ends when
the update is complete. Families still in the middle of a check when the update begins are told that the
chatbot is being updated and what to do in an emergency, and are told when it is available again. If one
could not be told, staff receive the alert "A WhatsApp message could not be delivered": phone that family.

**Withdraw from study** (the **⋮** menu of a case). Use this when a family asks to stop taking part.

**No patient data can be downloaded from the staff pages.** There is no export of cases, study data or
the Audit Log. The study's data (each family's answer to the study question, every check and the doctors'
triage and findings) stays in the database on Shalamar's server. Only Shalamar's IT staff can take it out,
on the server, and they de-identify it before it is used.

## 7. Administration (System Administrators)

| Page | Purpose |
|---|---|
| Staff Accounts | Create, change and disable accounts, and set the programmes of each person |
| Roles and permissions | Set the permissions of each role |
| Chatbot availability | Pause all chatbots, for example for maintenance, or one of them if there are several. Families who write are told only that the chatbot is not available and what to do in an emergency |
| Audit Log | View who did what, when, and to which case. Everyone sees a case number and a family reference; the names, numbers and notes of patients are hidden. It cannot be downloaded |
| Patient Registry → a family → Remove family | Delete a family's records on request. A safety copy is made first and is deleted after 14 days |

## 8. Data and privacy

- The following data is stored on Shalamar's server: the numbers and language of each family; the
  name, date of birth and MR number of each child; every check, message, check-in and medicine reminder;
  the triage recorded by doctors; staff accounts; and the Audit Log.
- Every night, an encrypted copy of this data is sent to Shalamar's separate backup server. The most recent
  14 copies are kept there.
- The data on Shalamar's server itself is not yet encrypted on disk. Only the backup copies are encrypted.
- Photos and files sent by families, locations and payment details are not stored.
- Data leaves the server only as WhatsApp messages (through Meta), as codes sent to Shalamar's own
  systems, and as the encrypted backup copies. Nothing about patients can be downloaded from the staff
  pages.
- The Audit Log records every case opened and every action.
- The Audit Log stores references only. It contains no phone numbers, names, MR numbers, words written by
  parents, medicines or notes, and the page shows none of these to anyone: every reader sees a case number
  and a family reference. The details of an entry about a family are kept with that family and deleted with it. A
  removed family is shown as "Removed family".
- Records are not deleted because of their age. They are kept until staff remove the family.
- System Administrators see the names and numbers of families in the Patient Registry, because they delete
  records there.

## 9. Important limits

### Alerts

- **Alerts appear only in the staff portal.** Staff receive no call, SMS or WhatsApp message. A new alert
  makes a sound while the portal is open. To show alerts on the computer's desktop as well, select
  **Desktop alerts on** under the bell.

Each alert has one of three levels. A new alert plays its level's sound once, shows a notice in the
portal for 12 seconds and is added under the bell. If desktop alerts are on, the computer also shows
"Shalamar Triage: urgent alert" or "new alert", without the family's name. No alert repeats; several
alerts that arrive together play one sound, that of the most serious.

| Level | Sound | Alert | Action |
|---|---|---|---|
| Urgent (red) | Two falling tones | Emergency result | Phone the family |
| | | Emergency: the family wrote an emergency in the chat | Phone the family |
| | | Emergency: swallowed something harmful or hurt | Phone the family |
| | | Emergency: the family wrote about an injury | Phone the family |
| | | The family sent an emergency message: phone them now | Phone the family |
| | | Sent to emergency, family can't get there: phone them | Phone the family |
| | | Check-in: not improving, emergency now | Phone the family |
| | | Reaction to a medicine reported | Phone the family |
| | | The chatbot could not answer a family's message: please phone them | Phone the family |
| | | The chatbot took too long to answer a family: please phone them | Phone the family |
| | | A chatbot reply could not be sent to a family: please check their chat | Read the chat; phone if needed |
| | | The service stopped before a reply was sent, and it can no longer be sent: please phone them | Phone the family |
| | | The chatbot is switched off: it does not fit the platform | Contact the developers |
| | | The chatbot's check-ins and reminders are failing: families may not get them | Contact the developers |
| | | Backups are not working: contact IT | Contact IT (System Administrators only) |
| Warning (amber) | One soft tone | Check-in: not improving | Phone the family |
| | | Check-in not answered | Phone the family |
| | | Check-in could not be sent: phone the family | Phone the family |
| | | Check-in due: phone the family (chatbot stopped) | Phone the family |
| | | A family wrote while the chatbot was paused | Read the messages |
| | | A stopped family is still writing | Read the messages |
| | | The service stopped before a reply was sent. It has been sent now: please check their chat | Read the chat |
| | | The chatbot sent cases in the wrong shape: their details are withheld | Contact the developers |
| | | The chatbot's check-ins and reminders took over 5 minutes: some may be late | Contact the developers |
| Information (grey) | A quiet tick | The family replied to a doctor | Read the reply |

Staff see the alerts of their own chatbots; System Administrators see the system alerts.

**Warning:** An emergency alert is seen only while the portal is open on a computer that someone is watching.

### Replies to emergencies

The reply to an emergency that a family types depends on the state of the family's access:

| State of the family | Reply to a typed emergency |
|---|---|
| An accepted code | Emergency reply, and an alert to staff |
| Consent not yet given, refused or withdrawn | Emergency reply, and an alert to staff |
| In conversation with a doctor | Emergency reply, and an alert to staff |
| The chatbot is stopped for the family, or paused | **Only a message that the chatbot is not available, to call Shalamar, and in an emergency to go there or call 1122. No emergency alert** |
| Previously accepted, now waiting for a **replacement** code | **Only "Please send your Shalamar code." No alert** |
| Registered, but **no** code ever sent | **Only "Please send your Shalamar code." No alert** |
| Access switched off, or not registered | **Only a message that the chatbot is for registered patients, with Shalamar's phone number. No alert** |

**Warning:** Tell every parent at registration that the chatbot cannot help until the code is sent.

- **The chatbot recognises words, not meaning.** It can miss an emergency that is described in words it
  does not know, and it can treat "she was unconscious last year" as an emergency. Never tell a family
  that the chatbot detects emergencies.
- **When a family writes while the chatbot is stopped or paused, staff receive one ordinary alert.** It is
  not an emergency alert, and it is not repeated for later messages. Read the messages, or phone the
  family. Only the button that reports a reaction to a medicine still raises an urgent alert.
- **An emergency sent as a voice note, photo or video is not understood.** The family is asked to type the
  message, and to go to Shalamar emergency or call 1122 if the child is very unwell. Staff receive no
  alert.

### Codes

- **A new code cancels the child's previous code immediately.** If that was the only code the family had
  sent, the family has no access until the new code is sent, even during a check. An emergency written in
  this period receives only the request for the code. Issue a new code only when it is needed, and ask the
  parent to send it immediately.
- **Adding another child does not interrupt the family's access.** The new child cannot be checked until
  that child's own code is sent. If the parent writes about the new child first, the chatbot asks for the
  code.
- **A code is valid only from the number it was issued for.**
- **Five incorrect codes lock the number for 15 minutes.** During this time the correct code is also
  refused.

### Changing or switching off a number

- **Correcting a number moves all records to the new number.** If a code was already accepted, the new
  number has access immediately. A code that is still waiting becomes invalid, and a new code must be
  issued. Check the new number carefully, because the person who holds it can use the chatbot for that
  child.
- **Switching a number off stops every reply, including replies to emergencies.** Switching it on again
  does not require a new code.

### Withdrawal from the study

- **Withdrawal does not delete any records.** Messages, check-ins and reminders from the chatbot stop, and
  the family is recorded as withdrawn from the study. Earlier messages and answers are kept. To delete them, use
  **Remove family**.
- **Staff cannot reverse a withdrawal.** If the family writes again, the chatbot asks both questions
  again. If the family agrees and says yes to the study, their answer is recorded as yes again.
- **A family that refuses consent is asked no questions**, and is told to call Shalamar if the child is
  unwell.
- **A family that says no to the study is checked as usual.** Their checks appear on the case pages, and
  their no is kept on the server.

### Messages from staff

- **After a staff member writes to a family, the chatbot does not reply for 15 minutes**, except to
  emergencies. Select **End chat** to let the chatbot reply earlier.
- **Messages from staff are not translated.** Write in the language that the family reads.
- Families see the sender as "Shalamar Hospital" and never see the name of the staff member. The case and
  the Audit Log show staff who sent each message.

### Undelivered messages

- **WhatsApp allows a free message only within 24 hours of the family's last message.** After that, a
  check-in is sent only if Meta has approved a template for it. If the check-in cannot be sent, staff
  receive an alert. Medicine reminders and messages from doctors are not delivered. Phone the family.
- **When WhatsApp reports that a message did not arrive, staff receive an alert to phone the family.** This
  includes medicine reminders. The absence of an alert does not confirm delivery: while a phone is off or
  has no internet connection, WhatsApp continues to try and reports nothing.
- **The conversation of a case marks such a message "Not delivered", with the reason.** A voice note that
  did not arrive is not marked, and neither is a message that belongs to no case, such as one sent while a
  family is registering.
- **A medicine reminder that is due while the chatbot is stopped or paused is skipped.** It is not sent
  later and there is no alert. Tell the family about that dose.

### Voice notes

- **Every message with a recording is also read aloud**, in the language of the family. Families are not
  asked: voice notes are on from the start. Once the family has agreed, the chatbot tells them once how to
  stop them. A family can write "voice off" or "voice on" (آواز بند, آواز آن) at any time.
- Names, dates and numbers are not spoken. The voice note says "your child" or "written in this message"
  instead.
- Messages written by doctors are not read aloud.

### When a chatbot does not answer

- The family is told that the chatbot is not available, whom to call and what to do in an emergency.
- **Staff receive an alert to phone the family.** The alert states "The chatbot could not answer a
  family's message", or that the reply took too long. It links to the case if there is one.
- The alert **"... chatbot is switched off: it does not fit the platform"** means that the chatbot did not
  start. The other chatbots continue to work. Inform IT.
- System status names the chatbot until it answers a family again. It notices a failure only when a family
  writes, or when check-ins and reminders fail three times in a row.
- **"Cases missing from this page"** on Triage Cases means that a chatbot's cases cannot be shown. Some may be
  urgent. Inform IT.

### Languages and children

- **Two Punjabi lines have no recording yet**: the study question and the reply to "no". Punjabi-speaking
  families receive them as text only.
- **Some text reaches Urdu-speaking families in English:** a medicine as the doctor entered it, and any
  line whose Urdu has not yet been agreed.
- **Families cannot add a child themselves.** Only Shalamar staff can add a child.

### Server failures

- System Administrators receive the alert **"Backups are not working: contact IT"** when a backup has
  failed or is late. The chatbots continue to work. Until the fault is corrected, a server failure could
  cause the loss of the most recent records.
- A message that arrived before a sudden stop and was not answered is **not** answered later. When the
  service starts again, the family is told that the chatbot was not available and what to do in an
  emergency, and staff receive an alert to phone the family.
- A reply that was ready but not sent before a sudden stop **is** sent when the service starts again, and
  staff receive the alert "The service stopped before a reply was sent". It is not
  sent after a stop of more than 24 hours, or if the chatbot has since been stopped or paused, or the
  family withdrawn. The alert then asks staff to phone the family.
