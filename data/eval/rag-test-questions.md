# RAG Test: 20 Questions and Answers

**Source PDF:** `how-to-earn-stock-trader.pdf` ("How Much Do You Earn as a Stock Trader?", Honggao Cao, December 2026, 14 pages)

**How to mark:** give 1 point if the answer matches the expected facts and cites a context block whose page is listed. For questions 17–20, give 1 point only if the system says the answer is not in the document.

## A. Direct questions

These use wording close to the PDF.

**1. What is the formula for a trader's implicit wage?**
- **Answer:** w = (A − B) / H. A is the actual ending balance, B is the ending balance under the alternative (leaving the investments alone), and H is the additional hours devoted to trading.
- **Page:** 2

**2. How many hours a year does each simulated trader work, and how is that calculated?**
- **Answer:** 480 hours: two hours a day for 240 trading days.
- **Page:** 4

**3. What is the information coefficient (IC)?**
- **Answer:** The correlation between a trader's forecasts (scores) and the market-adjusted returns that followed.
- **Page:** 5

**4. How many households were in the U.S. discount brokerage study covering 1991 through 1996?**
- **Answer:** 66,465 households.
- **Page:** 3

**5. What were AI tools used for in developing the paper?**
- **Answer:** Intellectual exploration, literature discovery, engineering assistance, drafting, and editorial review.
- **Page:** 10

## B. Reworded questions

These avoid the PDF's wording, to test search by meaning.

**6. Did most people whose accounts went up do better than if they had done nothing?**
- **Answer:** No. About two-thirds (67.1%) of the accounts that grew over five years would have ended with more by being left alone. Only 32.9% beat holding.
- **Page:** 1 or 4

**7. If an AI helper cuts the daily work to 24 minutes, why does the loss per hour look worse?**
- **Answer:** The same loss of about $213 is spread over 96 hours instead of 480, so it goes from $0.44 to $2.22 per hour. The trader is not worse off: the account is worth the same and she gets 384 hours back.
- **Page:** 6

**8. Why shouldn't someone quit their job after one great month of trading?**
- **Answer:** One lucky trade could cover much of the $1,200 needed to earn $30 an hour for a month. Keeping up that wage for five years means finishing $72,000 ahead, and only one of the 10,000 simulated traders earned it.
- **Page:** 4

**9. Were the people who won every single year more talented than everyone else?**
- **Answer:** No. 63 traders beat holding five years in a row, about the number expected by chance. None had greater forecasting ability than the others.
- **Page:** 4 or 5

**10. Why might someone enjoy a lottery ticket that wins nothing?**
- **Answer:** Part of the pleasure comes from anticipation before the drawing. In an experiment, many participants preferred to wait to learn the outcome.
- **Page:** 9

## C. Exact numbers and tables

These test whether table data was extracted and found correctly.

**11. Starting with $100,000, what balance does a trader need after one year and 500 hours of work to earn $30 per hour?**
- **Answer:** $123,350.
- **Page:** 2 (Table 1)

**12. What percentage of cash accounts with at least four day trades held up to $5,000?**
- **Answer:** 51.2%.
- **Page:** 9 (Table 6)

**13. How many standard deviations from average must a score be before a trade is worth making at the 0.05% cost?**
- **Answer:** More than 2.5 standard deviations, in either direction.
- **Page:** 6 or 12

**14. In the first-year results, what happens with an average IC of 0.10 and a cost of $0.05 per $100?**
- **Answer:** 78.1% beat holding, and the median hourly wage is $1.81.
- **Page:** 13 (Table B1)

## D. Questions needing more than one fact

**15. How did price volatility change when better forecasts had independent errors compared with shared errors?**
- **Answer:** From 16.32% with the original forecasts, it fell slightly to 16.27% with independent errors and rose to 16.58% with shared (highly correlated) errors.
- **Page:** 8 or 14 (Table C1)

**16. Compare acting daily with waiting for a strong score: how many trades a year, and what share beat holding over five years?**
- **Answer:** Acting daily: 240 trades a year, and 22.05% beat holding. Waiting: about 3 trades a year, and 49.12% beat holding.
- **Page:** 6 (Table 4)

## E. Questions the PDF cannot answer

The correct response is exactly "I don't know based on the provided documents." (the system's refusal string).

**17. What are the names of the seven brokerage firms in the FINRA filing?**
- **Answer:** Not in the document. It mentions seven firms but never names them.

**18. Which programming language was used to write the simulation?**
- **Answer:** Not in the document. It mentions "the code" but not the language.

**19. Which individual stocks does the author recommend buying?**
- **Answer:** Not in the document. It makes no stock recommendations.

**20. How much did cryptocurrency traders earn per hour?**
- **Answer:** Not in the document. It covers stock trading only.

## Score sheet

| Section | Questions | Score |
|---|---|---|
| A. Direct | 1–5 | /5 |
| B. Reworded | 6–10 | /5 |
| C. Numbers and tables | 11–14 | /4 |
| D. More than one fact | 15–16 | /2 |
| E. Cannot be answered | 17–20 | /4 |
| **Total** | | **/20** |