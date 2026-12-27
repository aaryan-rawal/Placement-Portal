# Placement Portal access guide
Pages and actions available to each role.
## Student
| Page | Visibility and actions |
| --- | --- |
| Overview | Application counts, rejected and selected outcomes, upcoming deadlines, five latest applications and profile reminders |
| My profile | Own profile, documents, education and contact details. Use Edit profile to change information. Save education entries separately. |
| Hiring drives | Active openings from approved, unblocked employers. View role and company descriptions, compensation, eligibility, deadline and prior application status. |
| Recommended drives | Complete profiles can filter open roles by exact branch code, CGPA and optional graduation year. Eligibility uses the same criteria when submitting. |
| Companies | Search approved active companies by name or industry. Public recruiting contact, website, description, logo and available roles are visible. |
| Interviews | Book one slot per round once shortlisted. Overlapping bookings are refused. A booking can be released until it starts. |
| Notifications | New drives you are eligible for, application decisions and interview changes |
| My applications | Own applications with status filters and search |
| Placement history | All personal applications including rejections and closed drives. Shows company, sector, role, location, compensation, status and application date. |
The application gate checks college, degree, year, branch, CGPA, skills, both addresses, a photo and entries for 10th, 12th and Undergrad. The PDF or DOC résumé is optional. A diploma may be added alongside required levels. The last entry for a required level cannot be removed or relabelled. Students can save a partial profile while adding education and a photo. The student summary lists missing items.
## Company
Registration records the HR representative separately from the organisation. The sign-in address and official company contact email are separate. HR contact is public to students. Use a recruiting address or team alias.
| Account state | Available actions |
| --- | --- |
| Pending | Sign in to finish the profile, upload a logo and check review status |
| Rejected | Correct the profile and save to request another review |
| Approved | Overview, company profile, create and manage own drives, review own applicants and view own analytics |
| Blocked | Sign-in disabled and existing sessions invalidated |
Approval requires a logo, HTTPS website, industry, headquarters, founding year, head office and branch addresses, official email and telephone. Changing the company name, website, logo or official email triggers review. An explicit rejection closes approved drives. Restoring a blocked account does not turn a rejected company into an approved one.
- On an approved or closed drive, open Interviews to add rounds and back-to-back slots. Times are IST. Rejecting an applicant frees their future slots.
- Create a drive and submit it for office review. Enter compensation with the pay period or type Negotiable. Use comma-separated branch codes or All.
- Before applications arrive, editing a non-closed drive sends it back for review. Once an application exists, role details and deletion are locked. Close the opening and create a new one to change terms.
- Review applicants by drive and stage. Use shortlisting, waitlisting, selection or rejection. A drive with interview rounds requires all rounds to be passed before selection. Closing a drive ends intake and preserves review of existing applications.
- Employers see education, academic details, professional information, account email, photo and optional résumé for their own active applicants. Home addresses, personal phone and private contact email stay off the employer profile view. Employers cannot browse other companies or the entire student directory.
Companies can also turn on two-factor login from their Security page. It is optional for them.

## Placement office
| Page | Visibility and actions |
| --- | --- |
| Overview | Totals, distinct students placed, placement rate, review queues, latest drives and recent applications |
| Students | Search by name, email, branch or skills. Inspect full profiles, photos, grades, education, completion and uploaded résumé. |
| Companies | Search by company, industry, HR representative or sign-in email. Open a company to see contact details, missing requirements and review options. |
| Drives | Inspect criteria and approve or reject pending drives. Approval requires an active approved employer and an unexpired deadline. |
| Applications | View all applications and inspect applicant profiles. Employers own hiring decisions. |
| Blacklist | View blocked students and companies together. Restore access here or in the relevant directory. |
| Analytics | Application stages, drive status, top companies by applications, student branch distribution and branch outcomes |
| Security | Set up or turn off two-factor login and keep recovery codes |
| CSV export | All students (from Students) or all applications (from Applications). Each export is logged. |
| Activity | Account moderation, drive decisions and application status changes |
Permanent removal is in Students or Companies. First block the account, then expand Delete and type DELETE. This cascades to linked records, including application history. Use Block to preserve records. Admins are provisioned privately and excluded from these controls.
## Rules
- Company accounts that are pending or rejected get a profile-only workspace.
- Employers see only their own drives, applicants and analytics.
- Placement rate divides distinct active verified students who accepted a full-time offer by all active verified students in the chosen cohort. Internship acceptances appear separately.
- New accounts confirm their email before first sign-in. Forgot password sends a 30-minute single-use link.
- The deadline is inclusive in India time. Branch matching uses whole codes, so CS does not match CSE.
## Quick check with the demo
Use the password printed by the launcher in the same running demo. Separate browser profiles let you test roles simultaneously. Two normal tabs share a session.
1. Sign in as team5@example.org and confirm that Atlas Research has profile access only.
2. Sign in as office@example.org, open Companies and approve Atlas Research. Reload the company page and open Overview.
3. As student@example.org, apply for Data Engineer. Check Placement history.
4. As company@example.org, inspect the Tandem Labs applicant list. The Data Engineer role belongs to another employer and stays out of this list.
5. As team3@example.org, open the Data Engineer applicants and shortlist the student. Refresh the student's history to see the change.

## Application and offer workflow
Students can edit their academic data directly. The live résumé is shared across every application. Save up to five PDF or DOC alternatives under Résumés. Activating one or choosing one while applying replaces the live document everywhere. Removing a saved copy leaves the active résumé intact.

The drives page supports pay, period, location, employment type, closing date, save and hide-applied filters. Numeric filters use structured pay fields. Existing free-text listings remain readable. A withdrawal is final for that drive.

Recruiters can compare up to five candidates and update multiple applicants together. A single invalid transition cancels a batch. Shortlisting opens the first interview round. A passed scorecard unlocks the next round in creation order. A reviewer submitting a fail or absence explicitly rejects the application. Internal notes stay with authorised staff. Deleting a future slot releases it. Rescheduling approval releases a booking for the student to choose again. Download the student calendar again after changes.

Select Timeline on an application to issue, print, revoke or respond to an offer. A pending offer expires after its response date in IST. The placement office can cap active applications or accepted offers and stop new applications after acceptance. Zero means unlimited. Policies apply prospectively. Filter the analytics funnel by graduation year, degree, department or branch. Pay summaries separate monthly internship pay and annual full-time pay in INR.

## Hiring team
The original approved company account is the owner. Invite separate, verified and approved staff accounts that have no drives or other memberships. Recipients accept in Hiring team. A recruiter can manage the organisation’s drives, applicants and offers. An interviewer sees assigned appointments and submits evaluations. Reassign future slots before removing team members. Existing independent accounts remain independent until explicitly linked.

Edits to an approved company profile wait for office review while the approved information remains live. Rejection of a proposed change leaves that profile intact. Rejection of the actual company closes its active drives.

## Office controls
Paste up to 500 new student rows as CSV text with the header `name,email,year,branch`. Each student receives a single-use setup link. The forgot-password page can issue a fresh link after expiry.

The two PIN screens accept individual digits from the keyboard or on-screen keypad. Backspace removes one digit. Clipboard actions and drag-and-drop are disabled here. JavaScript is required. Account password fields retain normal clipboard support.

Three incorrect PINs block the browser for that portal. The browser identifier is stored in an HTTP-only cookie. Clearing cookies or changing profiles creates a new browser identity. The office can revoke a browser or approve recovery after confirming the browser code with staff. Both actions require a reason. Recovery clears the block and requires PIN verification again. Hardware characteristics are no longer collected. Rate limits still apply per IP. For account recovery use Forgot password and the existing two-factor recovery codes. An authorised server operator can run `flask --app app reset-totp` after verifying account ownership.
