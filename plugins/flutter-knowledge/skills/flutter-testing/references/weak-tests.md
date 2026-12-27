# Which tests notice something

This breaks the code of a flow in many small ways, in a copy, and names every break that no test noticed and all code that no test reached:

```bash
python3 <the flutter-testing folder>/scripts/weak_tests.py --project <app> --code lib/feature/<feature> --tests test/stories/<flow>_test.dart
```

It takes a few minutes, and stories that you have read don't need it. It is for a flow where a fault costs money or trust, and for old tests. Go through its list with one question: would the person notice this in the app? A break in code that nothing uses is a reason to remove the code, not to test it.

## Old tests

A project can hold hundreds of tests that no fault would ever fail, and every change pays for them. Clean them up when the user asks for it, one flow at a time:

1. Tell the stories of the flow and run the command for them.
2. Run it again with `--each` and the old test files of that flow. It prints for each test how much it noticed, and how much of that no other test did.
3. An old test stays when it notices something the stories miss and a person would mind, such as what is drawn on a map, or when it is a table of cases. The rest has no use.
4. Show the user the list with these numbers, and delete after their yes.
