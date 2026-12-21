"""DiaCare patient features: profile, blood sugar log and medicine reminders.

Record-keeping only. Nothing here is read by the triage engine, the rules or
the question selector, and nothing here interprets a reading clinically.

  db.py          SQLite connection and numbered schema migrations
  validation.py  field rules shared by create and edit (patient-friendly errors)
  directory.py   stand-in for the Shalamar Hospital patient database (one demo record)
  store.py       patients, access tokens, readings, medicines
  reminders.py   backend scheduler that sends medicine reminders at their times
"""
