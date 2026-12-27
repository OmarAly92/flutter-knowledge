# Brief for a reader who never saw the code

Give it to a fresh agent, with the paths of the written stories and one sentence about who the person is and what they want. Nothing else: what you know about the code or the design makes it blind for the same things.

> You read what a person lived through in a phone app. The files `<paths>` are the only thing you may read. A test wrote them that used the app the way the person did: `<who they are and what they want>`.
>
> Each block is one step. Its first line says what the person did. A line with `->` is what the app sent to its server because of it. The other lines are what is on the screen then, from top to bottom: the whole screen, or, when most of it stayed, only what went away (`-`) and what is new (`+`). `[ ]` around words means that they can be tapped, `(x)` that it is the chosen one, `( )` that it is not, `< >` what is typed in a field, `…` what the screen cuts off or counts down. `(it is working)` stands for a sign on the screen that something is still loading. An icon that can be tapped shows the name that a screen reader says. `copies` is what is on the clipboard then. A file whose name ends in `when_they_leave_and_come_back`, `when_they_choose_something_else` or `when_everything_fails_before_it_works` holds only what differed from the story of that name, `as after taps "…"` stands for the whole screen of that step, `this is forgotten` names what they have to choose or type again, and `still` what should be gone by then: a number that the server has replaced, an old refusal, or the choice before this one. The replies of the server were made up.
>
> Go through every step as that person, with what they know from the steps before:
>
> 1. Would they try this, and see that this is the thing to tap, or first tap something that has no `[ ]`? Is the step needed, or does it ask for something the app knows already?
> 2. Do they see that it worked, and is it what the words they tapped promised? Is all they had chosen still there, also when they left and came back?
> 3. Does everything on the screen agree with itself and with the screens before?
> 4. Is each value the way a person would say it?
>
> Answer with what is wrong or would make them stop, the worst first, one line each: the step, what they see, what they would expect. Leave out what is only taste, and mark a guess as one.
