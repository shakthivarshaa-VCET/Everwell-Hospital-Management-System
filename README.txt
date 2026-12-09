EVERWELL MEDICAL CENTRE - HOSPITAL MANAGEMENT SYSTEM
====================================================

TECHNOLOGY
- Python 3.10 or later
- Flask (web application)
- SQLite (database; created automatically)
- HTML and CSS (user interface)

HOW TO RUN ON WINDOWS
1. Extract the ZIP file into a normal folder.
2. Open that folder in File Explorer.
3. Click the address bar, type cmd, and press Enter.
4. Install the required package:
      py -m pip install -r requirements.txt
5. Start the application:
      py app.py
6. Open this address in your browser:
      http://127.0.0.1:5000

LOGIN
Demo login credentials are configured locally.
Contact the project owner for access.

NORMAL HOSPITAL WORKFLOW
1. Departments: Add the hospital departments and floor/location.
2. Doctors: Add doctors and assign each doctor to a department.
3. Patients: Register each patient. Leave Patient ID blank to generate an ID automatically.
4. Appointments: Select the registered patient and doctor, then choose the appointment date and exact time.
5. Patient arrival: Use "Patient arrived / Check in" when the patient reaches the hospital.
6. Doctor consultation: Open the checked-in appointment and enter diagnosis, symptoms, medicines and treatment/advice.
7. Medical history: Saving the consultation automatically creates a new visit record. Previous visits are preserved.
8. Billing: Create a bill for the patient's consultation, medicines and room charges.

VALIDATION RULES INCLUDED
- Patient name is required and accepts letters, spaces, dots, apostrophes and hyphens.
- Patient age must be a whole number from 0 to 120.
- Gender must be Male, Female or Other.
- Phone must be a 10-digit Indian mobile number starting with 6, 7, 8 or 9.
- Patient issue, department details and doctor shift timing are required.
- Doctor and department IDs follow a restricted 2–12 character format.
- Doctor consultation fee and billing charges must be non-negative whole numbers.
- Appointment date/time cannot be in the past; the same doctor or patient cannot be double-booked in the same slot.
- A consultation requires a diagnosis; old medical history visits are preserved.
- Server-side checks are applied in Python, not only in the browser.

OPTIONAL VALIDATION TESTS
After installing requirements, run:
      py -m unittest test_validations

IMPORTANT NOTES
- This is an educational local demo, not a production hospital system.
- Use sample data only. Do not enter real patient medical or personal information.
- The demo login is fixed for learning purposes and must be replaced before any real deployment.
- SQLite data is stored in hospital.db in this project folder.
- Back up hospital.db before making major changes.
