---
name: paratactic
version: 1.0.0
description: How to write to another agent - short, flat sentences that keep their link words, so nothing has to be guessed. Load before you write a message to another session, a brief for a subagent, a follow-up to one, or a report to your lead, and when you shorten or pass on such a text. Covers splitting, because/but/if/unless, conditions, obligations, references, lists and a last check. Not for which tool or first line to use (peer-messages, use-subagents), nor for code, commit messages or quoted words.
---

# Paratactic

Write one idea in one sentence. Put the sentences side by side. **Keep the word that links them.**

The reader has only your text. It does not have your context, so it guesses what you leave out. A wrong guess becomes a
wrong action.

| Form | Example |
|------|---------|
| Nested: do not | The test, which failed because the disk, which nobody had checked, was full, passes now. |
| Bare: do not | The disk was full. The test failed. I freed 2 GB. |
| **Paratactic: do** | The disk was full, **so** the test failed. I freed 2 GB. The test passes now. |

## The rules

1. **One idea in a sentence.** Split a sentence that holds two facts, two groups, two orders or two conditions. A short
   clause and its reason or condition may stay together: "Delete nothing, because 1a2b3c is on no other branch."
2. **Keep the links.** Never cut these to save words:

   | Link | Words |
   |------|-------|
   | contrast | but, although, even if |
   | condition | if, only if, unless, until |
   | cause, result | because, so |
   | order | first, then, before, after |

   "And" does not replace "so" or "because". "Also" and "furthermore" can go.
3. **Condition first, then the action.** "If the owner agrees, delete the branch." For several conditions, number them. Say
   whether all must hold or one is enough.
4. **Give an exception its own sentence, right after its rule.** "Do not raise the limit. One exception: the owner confirms
   that the data is wrong."
5. **Order with a verb.** "Run the tests." Not "the tests should probably be run". A condition that always holds goes away.
6. **Say how binding it is:** must, may, or open. Say who decides. A plan is not a promise, and a guess is not a fact.
7. **Say what a claim rests on.** "I ran it on commit 1a2b3c." "I infer this from the log." "Not checked."
8. **Name the thing.** Write the file, commit, message ID or number. Not "it", "that one" or "the previous issue" when two
   things could be meant. If you do not know a name, a number or a time, say so.
9. **Finish every list item.** "Root login stays off. Forwarding stays on." Not "no root, forwarding", since nobody knows
   how far the "no" reaches.
10. **Whole sentences.** Keep "the", "not", "must" and "only". Do not write telegram style: in a trial it left
    6 of 12 questions about three messages open, and whole sentences left none.
11. **Everything in one message,** in this order: the request or the result, with its deadline. Then what must not happen. Then
    the reason. Then the detail.

## Shorten without losing

Cut whole points that the reader does not need. Do not cut words out of the points that stay. When you pass a text on, these
survive word for word: numbers, names, IDs, "must", "must not", conditions, exceptions, who decides, what is still open.
Quote a person's words exactly.

## Before and after

> For the six fields I could compare on the same accounts, or that have too few shared records, I found no renamed column.

One sentence hides two groups. Better:

> I checked six fields. Four can be compared, because they share accounts. None of the four was renamed. Two share too few
> records, so there a rename is still possible.

A whole message:

```text
ASK: May I delete the branch `old-login`? Please answer by 17:00.
Until you answer I delete nothing, because commit 1a2b3c is on no other branch.
I compared the branch with main at 14:10. Main lacks three commits by their IDs. Two of them are on main under other IDs.
The third is 1a2b3c. It changes `login.py`. I do not know whether anybody needs it.
If you need 1a2b3c, say where to put it. I put it there first. Then I delete the branch.
If you do not need it, say so. Then I delete the branch.
```

A brief has the same sentences under its labels:

```text
Goal: The login page loads faster.
Known: The page loads a 2 MB image. The start page uses the same image, and there it must stay large.
You may change files in `login/` only. You must not change the image file, because the start page needs it.
First measure the load time. Then make the change. Then measure again in the same way.
If the gain is 20 percent or more, commit the change. If it is less, undo the change and commit nothing.
Return: both load times, the gain in percent, and the commit if there is one.
```

## Last check, before you send

Read it once as somebody who knows nothing of your work:

- Can every "why", "when", "unless" and "who decides" be answered from the text?
- Is there a sentence with two ideas, or two neighbours whose link must be guessed?
- Could a word such as "it" or "no" mean two things?
- Is anything stated as fact that you did not check?

Never make a text shorter by making it unclear. A clear message may be longer, but it stays within its limit.
Put more detail in a file and name the file.
