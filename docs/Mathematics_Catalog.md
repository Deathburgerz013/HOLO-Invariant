# Mathematics Catalog

The [Mathematics Spine](Mathematics_Spine.md) supplies the order of this catalog. This first pass lists established results across its nine mathematical sections.

## Reading key

Read each row from left to right. **Result** names the rule or theorem. **Scope** gives the objects and hypotheses. **Symbols** defines the notation for that row. **Statement** records what follows. **Basis** gives a proof sketch or the result it follows from. \(\forall\) means “for every,” \(\Rightarrow\) means “implies,” \(\iff\) means “if and only if,” and \(\circ\) means “compose, rightmost first.”

Add new rows under the existing section names. When a result has several forms, record the assumptions shared by those forms and the reasoning that connects them. When a form needs an additional assumption, include it in its scope. Link revisions to the earlier entries they refine.

| Section | Result | Scope | Symbols | Statement | Basis |
| --- | --- | --- | --- | --- | --- |
| Logic and foundations | Modus ponens | Propositions in classical propositional logic | \(P,Q\) are propositions | From \(P\) and \(P\Rightarrow Q\), infer \(Q\). | In the truth table for implication, if \(P\) and \(P\Rightarrow Q\) are both true, \(Q\) is true. |
| Logic and foundations | Quantifier negation | Classical first-order logic | \(P(x)\) is a predicate on the domain | \(\neg\forall x\,P(x)\iff\exists x\,\neg P(x)\). | A universal statement is false exactly when a domain element fails its predicate. |
| Set theory | De Morgan's laws | Subsets of a common universe | \(A,B\) are subsets, \(A^c\) is the complement of \(A\) | \((A\cup B)^c=A^c\cap B^c\) and \((A\cap B)^c=A^c\cup B^c\). | Check membership on both sides using the propositional De Morgan laws. |
| Set theory | Cantor's theorem | Any set \(A\) | \(\mathcal P(A)\) is its power set, \(f\) maps \(A\) into \(\mathcal P(A)\) | \(\mathcal P(A)\) has strictly larger cardinality than \(A\). | Singletons give an injection. The set of \(a\in A\) with \(a\notin f(a)\) differs from every \(f(a)\) at \(a\), ruling out a surjection. |
| Number systems and arithmetic | Division algorithm | Integers \(a,d\) with \(d>0\) | \(q,r\) are the quotient and remainder | There are unique integers \(q,r\) with \(a=dq+r\) and \(0\le r<d\). | Choose \(q=\lfloor a/d\rfloor\). Two valid remainders would differ by a multiple of \(d\) strictly between \(-d\) and \(d\). |
| Number systems and arithmetic | Fundamental theorem of arithmetic | Integers \(n>1\) | \(n\) is an integer to factor | Each \(n\) has a prime factorization unique up to order. | Strong induction gives existence. Euclid's lemma matches a prime on one side of two factorizations with an equal prime on the other, allowing cancellation. |
| Algebra | Rank–nullity theorem | Linear map between vector spaces over one field, with finite-dimensional domain | \(T\colon V\to W\), \(\ker T\) is the kernel, \(\operatorname{im}T\) is the image | \(\dim V=\dim\ker T+\dim\operatorname{im}T\). | Extend a kernel basis to one for \(V\). Images of the added basis vectors form an image basis. |
| Algebra | Inverse of a product | Elements of a group | \(a,b\) are elements, \(e\) is the identity, \(a^{-1}\) is the inverse | \((ab)^{-1}=b^{-1}a^{-1}\). | Multiply \(ab\) by \(b^{-1}a^{-1}\) on each side and use associativity to obtain \(e\). |
| Geometry and topology | Euclidean triangle angle sum | A nondegenerate triangle in the Euclidean plane | \(\alpha,\beta,\gamma\) are interior angles | \(\alpha+\beta+\gamma=180^\circ\). | Draw a parallel to one side through the opposite vertex. Alternate interior angles place all three angles on a straight line. |
| Geometry and topology | Continuous image of a compact space | Continuous map between topological spaces with compact domain | \(f\colon X\to Y\), \(f(X)\) is the image | \(f(X)\) is compact. | Pull an open cover of the image back to the domain. A finite subcover of the domain yields a finite subcover of the image. |
| Analysis and continuity | Geometric series | Real \(a,r\) with \(\lvert r\rvert<1\) | \(a\) is the first term, \(r\) is the common ratio, \(n\) starts at zero | \(\displaystyle\sum_{n=0}^{\infty}ar^n=\frac{a}{1-r}\). | Multiply the finite sum through term \(N\) by \(1-r\) to obtain \(a(1-r^{N+1})\), then use \(r^{N+1}\to0\). |
| Analysis and continuity | Intermediate value theorem | Real-valued \(f\) continuous on a closed interval \([a,b]\), \(a<b\) | \(y\) is a value between \(f(a)\) and \(f(b)\), inclusive | Some \(c\in[a,b]\) satisfies \(f(c)=y\). | An interval is connected. Its continuous image is connected in \(\mathbb R\) and therefore contains every point between its endpoints' images. |
| Probability, statistics, and measure | Bayes' theorem | Events \(A,B\) with \(P(A)>0\) and \(P(B)>0\) | \(P\) is probability, \(P(A\mid B)\) is conditional probability | \(\displaystyle P(A\mid B)=\frac{P(B\mid A)P(A)}{P(B)}\). | Both conditional forms give \(P(A\cap B)\) when multiplied by the probability of the conditioning event. |
| Probability, statistics, and measure | Linearity of expectation | Integrable random variables on a common probability space | \(X,Y\) are random variables, \(a,b\) are real scalars, \(\mathbb E\) is expectation | \(\mathbb E[aX+bY]=a\,\mathbb E[X]+b\,\mathbb E[Y]\). | Expectation is integration with respect to the probability measure. Apply linearity of the integral. |
| Discrete mathematics and computation | Handshaking lemma | Finite undirected graph, counting a loop twice in the degree | \(V,E\) are vertices and edges, \(\deg(v)\) is the degree of \(v\) | \(\displaystyle\sum_{v\in V}\deg(v)=2\,\lvert E\rvert\). | Count edge endpoints once by vertex and once by edge. |
| Discrete mathematics and computation | Pigeonhole principle | A finite set \(A\) with more elements than a finite set \(B\) | \(f\colon A\to B\) is a function | \(f\) maps at least two distinct elements of \(A\) to the same element of \(B\). | An injection would assign a distinct target to every element of \(A\), requiring at least as many elements in \(B\). |
| Category theory | Composition of functors | Functors \(F\colon\mathcal A\to\mathcal B\) and \(G\colon\mathcal B\to\mathcal C\) | \(F,G\) map objects and arrows, \(\circ\) composes maps or arrows as appropriate | \(G\circ F\colon\mathcal A\to\mathcal C\) is a functor. | Its object and arrow maps are the corresponding composites. Each factor preserves identities and composition, so the composite does too. |
| Category theory | Uniqueness of a terminal object up to unique isomorphism | Terminal objects \(T,U\) in the same category | An object is terminal if each object has exactly one arrow into it | There is a unique isomorphism \(T\to U\). | The unique arrows \(T\to U\) and \(U\to T\) compose to the identities because the identities are the unique endomorphisms of terminal objects. |

## Executable checks

### De Morgan's laws

From the repository root, run `python -m holosim.math_test_engine de-morgan`.
The check compares both identities on every ordered pair of subsets of
`{0, 1}`. The JSON report includes the universe, case counts, and the first
counterexample for any failing identity. The proof basis is in the catalog
row above. A bounded match covers this universe and the evaluated expressions.

Add `--demonstrate-counterexample` to replace the intersection on the right
side of the first identity with a union. The check reports a concrete mismatch
and exits with status `1`. The ordinary check exits with status `0`.
