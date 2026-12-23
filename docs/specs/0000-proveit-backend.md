# Spec 0000: ProveIt backend, first release

Status: published. This is the parent spec. Each build step in `docs/progress/STATUS.md` gets its own short spec before coding.

## Problem Statement

A JEE student stuck on a Problem usually gets either nothing or the full answer. The full answer feels like understanding, but it doesn't show the student where their thinking went wrong or whether they could solve the next Problem alone. Guardians can't tell either: they see time spent, not what their child can do.

## Solution

An AI tutor that asks how the student approached the Problem, works out the likely mistake and gives just enough help. The student then proves they understand by solving a Fresh Problem alone. Progress separates help from independent work, Concepts come back for revision, and Guardians see an honest, rough Overview.

This repo delivers the backend API and one internal screen for approving content. It is sized for 2,000 to 3,000 students, with room to grow.

## User Stories

### Visitors

1. As a Visitor, I want to browse Subjects, Units, Chapters and Concepts, so that I can see what ProveIt covers before signing up.
2. As a Visitor, I want to try a sample Lesson with the live tutor, so that I can judge whether it helps me.
3. As a Visitor, I want to be told when my free replies run out, so that I know signing up is the next step.
4. As the business, I want per-Visitor, per-address and total daily limits on live AI, so that bots can't run up the bill.
5. As a Visitor, I want my sample chat deleted within 24 hours, so that nothing about me is kept.

### Accounts and consent

6. As a student, I want to sign in with Google, so that I don't need another password.
7. As an adult student, I want to consent for myself, so that I can start straight away.
8. As a student under 18, I want to send my Guardian an approval email, so that I can get access.
9. As a student under 18, I want to use the sample Lesson while I wait, so that I'm not blocked completely.
10. As a Guardian, I want to approve from a link in an email, so that consent is quick.
11. As a Guardian, I want an account linked to each of my children, so that I can manage them together.
12. As a Guardian, I want to withdraw consent at any time, so that I stay in control.
13. As a student or Guardian, I want access to stop at once and data to be deleted within 7 days when an account is deleted or consent is withdrawn, so that the request is respected.
14. As the business, I want every consent and withdrawal recorded permanently, so that we can prove what was agreed.

### Learning

15. As a student, I want to pick a Concept or Problem myself, so that I can work on what I'm stuck on.
16. As a student, I want the AI to suggest what to do next, so that I don't have to plan everything.
17. As a student, I want Lessons that mix explanations, worked examples and Problems, so that I learn in the way that suits the topic.
18. As a student, I want Lessons that can cover several Concepts or Chapters, so that I can connect ideas.
19. As a student, I want to ask for help before answering, so that I'm not forced to guess when I can't start.
20. As a student, I want the tutor to ask about my reasoning, so that it addresses my actual mistake.
21. As a student, I want the tutor to say when it isn't sure what went wrong, so that I'm not misled.
22. As a student, I want Hints that build up step by step, so that I get only as much help as I need.
23. As a student, I want to see the full solution after using every Hint and trying again, so that I'm never permanently stuck.
24. As a student, I want a Fresh Problem after getting help, so that I can check I can do it alone.
25. As a student, I want the tutor to choose a sensible next step when I fail a Fresh Problem, so that I don't just repeat the same struggle.
26. As a student, I want my work saved, so that I can close the app and carry on later on any device.
27. As a student, I want to save photos of my notebook with my work, so that everything is in one place.
28. As a student, I want to be told when I'm partly right on a multiple-correct Problem, without being told which options, so that I can keep thinking.
29. As a student, I want to know when my daily replies are nearly used up, so that I can plan.
30. As a student who has reached the cap, I want to keep solving Problems and reading approved Hints, so that I can still study.

### Progress and revision

31. As a student, I want Assisted and Independent Solves shown separately, so that my progress is honest.
32. As a student, I want each Concept to show as not started, learning, solved alone or solved alone again later, so that I know where I stand.
33. As a student, I want Concepts to come back for revision based on how I'm doing, so that I don't forget them.
34. As a Guardian, I want a rough and accurate Overview for each child, so that I know how they're doing.
35. As a student, I want my chats, photos and mistakes hidden from my Guardian, so that I can make mistakes freely.

### Plans and payments

36. As a free student, I want two full Concepts with the live tutor, so that I can judge the real product.
37. As a free student, I want to see what is locked, so that I know what Premium adds.
38. As an adult student or Guardian, I want to buy a 1, 3 or 12 month Pass, so that Premium fits my budget.
39. As a payer, I want to pay on Razorpay's page, so that my card details are safe.
40. As a payer, I want Premium to start as soon as payment is confirmed, so that I don't wait.
41. As a payer, I want never to be charged twice for one purchase, so that I can trust the app.
42. As a payer, I want a full refund within 7 days, so that buying is low risk.
43. As a Guardian who withdraws consent, I want the unused days refunded, so that I don't pay for nothing.
44. As staff, I want to issue refunds and have every one logged, so that money is traceable.

### Content

45. As a content author, I want to upload files in the agreed format and get errors in plain English, so that I can fix them myself.
46. As a content author, I want AI to draft Problems in batches, so that we reach 200 to 500 per Chapter.
47. As an Approver, I want a second AI's answer compared with the proposed one, so that I can spot wrong answers.
48. As an Approver, I want to see maths and images exactly as students will, so that I catch display errors.
49. As an Approver, I want to edit, approve or reject with a note, so that only good content goes live.
50. As a student, I want changes to an approved Problem to leave my past work intact, so that my history still makes sense.
51. As the content team, I want to see mistakes the tutor found that weren't listed, so that we can add them.
52. As the content team, I want to choose which Concepts are free, so that we can change the offer.

### ML team and operations

53. As the ML team, I want full Attempt history under anonymous IDs, so that we can train models without personal data.
54. As the ML team, I want to plug in any model behind one interface, so that the app doesn't change when the model does.
55. As the ML team, I want to run a new model silently beside the live one, so that we can compare them safely.
56. As the business, I want the model, tokens, cost and response time recorded for every AI request, so that we know the cost per student.
57. As the business, I want limits and prices changeable without a code change, so that we can test them.
58. As a screen developer, I want an accurate API description, so that I can build without guessing.
59. As the tech team, I want to switch AI models with a setting, so that we can try several without changing code.
60. As the tech team, I want to run the same student conversations through different models, so that we can choose on quality, cost and speed.

## Implementation Decisions

### Shape

- A stateless API with routers, services and repositories. All state lives in Postgres or Redis, and slow work runs in background jobs.
- Every outside service (model provider, Google sign-in, Razorpay, email, file storage) sits behind a small interface.

### Content

- The import reads the content team's YAML format. Problems and Concepts keep the codes used there.
- All content belongs to a Content Set that can be switched per Concept without a code change (ADR-0007). Each source has its own converter into the one format.
- `also_tests` maps to Supporting Concepts. Only the Main Concept gets progress.
- Each Problem has exactly four Hints: nudge, principle, guided step and walkthrough.
- Problems are versioned, and an Attempt keeps the version it was made on. Editing an approved Problem creates a new draft while the approved version stays live.
- The Likely Mistake list is closed for content. The live tutor can suggest an unlisted mistake, as a question, and it is logged separately.
- Drafting and approval follow ADR-0005.

### Attempts and marking

- Code marks answers against the answer key. Numerical answers use the Problem's tolerance, and multiple-correct needs the exact set.
- Any tutor reply, Hint or solution during an Attempt makes a correct answer an Assisted Solve.
- Reading the solution after solving changes nothing. Opening a Problem, even without answering, means it is no longer fresh.
- Every action is recorded as an event. Repeated submissions of the same request have no extra effect.

### Tutor

- LangGraph runs the tutor (ADR-0002), and each conversation's state is saved so it can resume.
- The AI model is not decided (ADR-0004). One gateway supports several providers, and provider, model and region are set separately for tutoring, drafting Problems and checking answers.
- The graph and prompts don't depend on features only one provider has.
- The agent chooses the next teaching step. Code, not the prompt, enforces marking, the solution lock, the Assisted Solve rule and the daily cap.
- The agent receives Hints as they unlock, and never receives the answer or solution while they are locked.
- For the next Problem, code prepares a short list of approved, unseen Problems the student can access, and the agent picks from it.
- Lessons are either published by the content team or built by the agent from approved material the student can access.
- Default daily limits on AI-written replies are 5 for Visitors, 15 for Free and 60 for Premium. Students reset at midnight IST; Visitors have a 24-hour window. Marking and approved Hints don't count.

### Progress and revision

- Mastery sits behind the interface in ADR-0006, and fixed rules are its first implementation.
- Revision starts at 2 days, roughly doubles after each Independent Solve, and returns to 2 days after a failed or Assisted Solve.
- The Guardian's Overview comes from the same records as the student's own progress, so the two can't disagree.

### Accounts and consent

- Under-18s can't use personal features until consent is active. This is checked on the server for every request.
- A student has one Guardian for now, and a Guardian can have several students.
- The Guardian check is replaceable, so that stronger ID verification can be added.

### Plans and payments

- Passes follow ADR-0003. Razorpay's confirmation is verified by signature, and processing the same one twice has no extra effect.
- Access is decided in one place, from the student's plan and the Concept's free setting.
- Payment records are kept for as long as the law requires, separately from deletable data.

### Photos

- Up to 10 a day per student, in private storage with short-lived links. Location data is removed on upload.

## Testing Decisions

- Good tests check what a caller sees, not how the code works inside.
- **Main test boundary: the HTTP API**, with real Postgres and Redis. Background jobs run through the real queue code.
- **Stand-ins only for outside services:** model provider, Google, Razorpay, email, file storage and the clock.
- **Second boundary: the Mastery interface.** One shared set of tests runs against every model, including the rule that Assisted Solves never raise Mastery.
- **Tutor quality** is measured separately with real models on a fixed set of made-up student conversations: answer leaks, correct diagnosis, invented physics, cost and speed. Any model can be run on it, so results are comparable. It doesn't run on every change, because it costs money and results vary.
- Must-have scenarios: no access without consent, no data from another student, Guardians can't reach private data, the solution can't be obtained early, the cap holds under simultaneous requests, duplicate payment confirmations, and deletion within 7 days.
- #9 sets the pattern: tests use real services, and "down" means a port where nothing is listening, not a mock.

## Out of Scope

- Student and Guardian screens
- AI reading of Notebook Photos
- Typed algebraic answers and partial marks
- Auto-renewing subscriptions
- The ML model itself
- Languages other than English
- Stronger Guardian ID verification
- Choosing the final AI model
- Choosing production hosting and email providers

## Further Notes

- **Content is the biggest gap.** The first pack has 39 draft Concepts and 202 past questions as one-line paraphrases, but no complete Problems. The format also has no Unit, main explanation or worked examples.
- **The pilot's 6 Concepts still need choosing.** This Chapter alone has 39.
- **The cost per student is unconfirmed** until a model is chosen (ADR-0004).
- The launch conditions are listed in `docs/progress/STATUS.md`.
