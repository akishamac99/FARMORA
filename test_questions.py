# test_questions.py
# Checks which questions Farmora answers or refuses, and which document
# each answer comes from.
# Run:  python test_questions.py

from retrieve import find_context, list_sources

TESTS = [
    # (question, what should happen, a source the answer must come from)
    # Sources are "<topic number> <TOPIC>" from the knowledge base headers.
    ("How do I prepare the land for hybrid rice?", "answer", "1.3 Rice Land Preparation"),
    ("How do I make compost at home?", "answer", "7.4 Home Composting (Bins and Heaps)"),
    ("How can I prevent African swine fever?", "answer", "8.6 African Swine Fever (ASF)"),
    ("what is pigery", "answer", "8.3 Organic Hog Raising"),
    ("How do I raise organic chickens?", "answer", "8.2 Organic Poultry (Chicken) Raising"),
    ("What is mokusaku and how is it used?", "answer", "7.9 Wood Vinegar (Mokusaku)"),
    ("How do I grow strawberry runners?", "answer", "3.11 Strawberry Runner (Planting Material) Production"),
    ("How do I grow tomatoes?", "answer", "4.5 Tomato Production (Container/Home Garden)"),
    ("What are the symptoms of nitrogen deficiency in rice?", "answer", None),
    ("How do I raise goats?", "answer", "8.4 Small Ruminants (Goats and Sheep)"),
    ("What are the benefits of rotational grazing?", "answer", "2.3 Corn-Livestock Integrated Farming System"),
    ("When is the best time to plant ampalaya?", "answer", "4.3 Ampalaya / Bitter Gourd Production (Container/Home Garden)"),
    # Rare words found through the headings and TERM_ALIASES
    ("What is fertigation?", "answer", "7.10 Fertigation"),
    ("How do I do air layering?", "answer", "9.2 Asexual (Vegetative) Plant Propagation"),
    ("how do I make FPJ?", "answer", "7.7 Organic Concoctions (Korean Natural Farming Inputs)"),
    ("What is vermicomposting?", "answer", "7.5 Vermicomposting"),
    ("How do I grow lettuce?", "answer", "6.10 Lettuce Production (Upland)"),
    # "rice hull" is a compost material, not a question about rice
    ("How do I use carbonized rice hull in compost?", "answer", None),
    ("what is the best weather to plant mango", "refuse", None),
    ("When should I plant rice?", "refuse", None),
    ("How do I grow sweet potato?", "refuse", None),
    ("what is bakery", "refuse", None),
    ("How do I raise tilapia?", "refuse", None),
    ("How do I grow durian?", "refuse", None),
    ("How do I take care of a cow?", "refuse", None),
    ("Who won the NBA finals?", "refuse", None),
    ("How do I invest in stocks?", "refuse", None),
    ("how to cook adobo", "refuse", None),
]

results = []

for question, expected, document in TESTS:
    context = find_context(question)
    got = "answer" if len(context) > 0 else "refuse"
    sources = list_sources(context)

    passed = got == expected
    if passed and document is not None:
        passed = document in sources

    if question.startswith("How do I use carbonized rice hull"):
        passed = passed and not any(source.startswith("1.") for source in sources)

    results.append((passed, expected, got, question, sources))

print("\n================ RESULTS ================")
for passed, expected, got, question, sources in results:
    label = "PASS" if passed else "FAIL"
    print(f"{label}  expected {expected:6}  got {got:6}  {question}")
    if sources:
        print("      sources:", "; ".join(sources))

total_passed = sum(1 for result in results if result[0])
print(f"\n{total_passed} of {len(results)} passed")