"""Broad general curriculum baked into every Odin AI.

A topic AI must still know the basics of everything: science, maths,
coding, history/geography, language, study skills and everyday reasoning,
in English and Hinglish. This module is that shared core:

- KNOWLEDGE / GUIDES: concept and how-to entries matched by the same
  relevance-gated concept layer as GENERAL_KNOWLEDGE (model-first for
  open questions; these are the reliable offline floor, not a cage).
- answer(): general reasoning + language engine (fractions, primes,
  logarithms, probability, synonyms/antonyms/plurals/tenses) - whole
  families, any numbers/words, never one-off patches.
- training_rows(): the same curriculum as SFT examples, baked into
  creation and fine-tuning so the local model itself learns the core.
- plan_block(): domain-aware answer plan injected into the model prompt
  (planner + verifier hints) so small models structure answers well.
"""
import math
import re
from fractions import Fraction

# ---------------------------------------------------------------- knowledge
# (keys, answer) - keys are distinctive phrases; longest match wins.
KNOWLEDGE = [
    (("layers of building an ai", "order should i learn to build an ai",
      "how to build an ai layer", "ai building layers",
      "8 layers", "eight layers"),
     "The 8 basic layers of building an AI, in learning order: 1. Backend (APIs, databases, auth - the server every AI feature sits on), 2. LLM (tokens, context window, embeddings, prompting), 3. RAG (retrieve your documents and answer grounded in them), 4. AI Agents (plan, call tools, loop with guardrails), 5. Evals (held-out tests, graders, hallucination checks), 6. AI System Design (routing, latency, cost, fallbacks), 7. AI Security (prompt injection, secret handling, tool permissions), 8. Deployment (hosting, health checks, updates, rollback). Odin maps each layer to a built-in component: local API server, local GGUF model, advanced local RAG, self-learning and teacher-exam loops, odin audit and benchmark, model planning with cloud-train/PC-merge, secret-free exports with odin proof, and one-command deploy with rollback."),
    # science
    (("lightning before thunder", "thunder after lightning", "see lightning"),
     "We see lightning before we hear thunder because light travels much faster than sound: light reaches your eyes almost instantly, while sound covers only about 343 metres per second. Counting the seconds between the flash and the thunder and dividing by 3 gives the storm's distance in kilometres."),
    (("ph scale", "what is ph"),
     "The pH scale measures how acidic or alkaline a solution is, from 0 to 14. Below 7 is acidic (lemon juice ~2), exactly 7 is neutral (pure water), and above 7 is alkaline/basic (soap solution ~9-10). Each step is 10 times stronger than the previous one, so pH 3 is 100 times more acidic than pH 5."),
    (("ice float", "ice floats"),
     "Ice floats because solid ice is less dense than liquid water. When water freezes, its molecules form an open crystal lattice with gaps, so the same mass takes more volume. That is why about 90% of an iceberg sits below the surface and lakes freeze from the top, protecting life below."),
    (("refrigerator cool", "fridge cool", "refrigerator work"),
     "A refrigerator cools by circulating a refrigerant through a cycle: the compressor squeezes it into a hot high-pressure gas, coils at the back release that heat to the room as it condenses to liquid, then it expands through a narrow valve inside the fridge, evaporating and absorbing heat from the food compartment. It moves heat out; it does not create cold."),
    (("mitosis",),
     "Mitosis is cell division for growth and repair: one cell copies its chromosomes, lines them up in the middle, pulls the copies to opposite ends, and splits into two identical daughter cells with the same chromosome number. Your body uses mitosis to heal wounds and replace skin cells."),
    (("leaves change colour", "leaves change color", "autumn leaves"),
     "Leaves change colour in autumn because the green pigment chlorophyll breaks down as days shorten. The yellow and orange pigments (carotenoids) that were hidden underneath become visible, and some trees also make red anthocyanins. The tree is reclaiming nutrients before dropping the leaf for winter."),
    (("vaccine work", "how vaccines work", "vaccine"),
     "A vaccine trains your immune system safely: it introduces a harmless piece or weakened form of a germ so your body makes antibodies and memory cells against it. Later, if the real germ attacks, your immune system recognises it immediately and destroys it before you get seriously ill."),
    (("seasons on earth", "why seasons", "cause seasons"),
     "Seasons are caused by Earth's axis being tilted about 23.5 degrees. As Earth orbits the Sun, each hemisphere takes turns leaning toward the Sun, receiving more direct sunlight and longer days (summer), then leaning away (winter). It is the tilt, not Earth's distance from the Sun, that makes seasons."),
    (("mass and weight", "mass vs weight", "difference between mass"),
     "Mass is the amount of matter in an object, measured in kilograms, and stays the same everywhere. Weight is the force of gravity pulling on that mass, measured in newtons (weight = mass x g). On the Moon your mass is unchanged but your weight is about one-sixth, because lunar gravity is weaker."),
    (("antibiotic resistance",),
     "Antibiotic resistance happens when bacteria evolve to survive a medicine: random mutations make a few bacteria resistant, the antibiotic kills the rest, and the resistant ones multiply. Misusing antibiotics - taking them for viral colds or stopping a course early - speeds this up, which is why they must be used only when prescribed."),
    (("newton third law", "newton's third law", "third law of motion"),
     "Newton's third law: for every action there is an equal and opposite reaction. When you push against a wall, the wall pushes back on you with the same force. A rocket works this way too - it throws gas downward, and the gas pushes the rocket upward."),
    (("ecosystem",),
     "An ecosystem is a community of living organisms interacting with their physical environment - plants, animals, microbes, soil, water and sunlight together. Energy flows from producers (plants) to consumers to decomposers, while nutrients cycle. A pond, a forest and even a garden are ecosystems."),
    (("moon gravity weaker", "gravity on the moon", "moon gravity"),
     "The Moon's gravity is weaker because the Moon has much less mass than Earth - about 1/81st. Surface gravity there is about 1.6 m/s^2 versus 9.8 m/s^2 on Earth, so you would weigh roughly one-sixth as much and could jump much higher."),
    (("ohm law", "ohm's law"),
     "Ohm's law relates voltage, current and resistance: V = I x R. Voltage (volts) equals current (amperes) multiplied by resistance (ohms). Example: a 12 V battery across a 4 ohm resistor drives I = V/R = 12/4 = 3 amperes of current."),
    (("rainbow form", "rainbows form", "how rainbow"),
     "A rainbow forms when sunlight enters raindrops, bends (refraction), reflects inside the drop, and bends again on leaving. Each colour bends by a slightly different angle, so white light splits into the spectrum - red on the outer edge, violet on the inner. You see it with the Sun behind you and rain in front."),
    (("natural selection", "evolution"),
     "Evolution by natural selection: organisms vary, and those whose traits help them survive and reproduce pass those traits to their offspring. Over many generations the population changes - for example, moths that blended with sooty trees survived better during industrial pollution. It is slow, undirected, and driven by the environment."),
    (("black hole",),
     "A black hole is a region where so much mass is packed into so little space that gravity is overwhelming - nothing, not even light, can escape past its boundary, the event horizon. They form when very massive stars collapse, and we detect them by how they bend light and pull on nearby stars and gas."),
    (("dna", "what is dna"),
     "DNA (deoxyribonucleic acid) is the molecule that stores genetic instructions in every living cell. It is a double helix of four bases - A, T, C and G - whose sequence encodes how to build proteins. You inherit half your DNA from each parent, which is why children resemble their families."),
    (("photosynthesis equation", "equation of photosynthesis"),
     "The photosynthesis equation is: 6CO2 + 6H2O + sunlight -> C6H12O6 + 6O2. In words: carbon dioxide plus water, using light energy in green leaves, produces glucose (the plant's food) and releases oxygen - the oxygen we breathe."),
    # coding
    (("variable in programming", "what is a variable"),
     "A variable is a named container that stores a value in a program, like age = 17. You can read it, change it, and use it in calculations. The name lets you refer to the value without remembering where it sits in memory."),
    (("list and tuple", "list vs tuple", "tuple in python"),
     "In Python a list is mutable - you can add, remove or change items after creating it: [1, 2, 3]. A tuple is immutable - once created it cannot change: (1, 2, 3). Use lists for collections that grow or change, tuples for fixed data like coordinates."),
    (("html stand for", "what is html"),
     "HTML stands for HyperText Markup Language. It is the standard language for structuring web pages - headings, paragraphs, links, images and forms are described with tags like <h1> and <p>, and the browser renders them. CSS styles the page and JavaScript makes it interactive."),
    (("recursion",),
     "Recursion is when a function calls itself to solve a smaller version of the same problem, until it reaches a base case that stops the calls. Example: factorial(n) = n x factorial(n-1), with factorial(0) = 1 as the base case. Without a base case it would call itself forever."),
    (("binary search",),
     "Binary search finds a value in a sorted list by checking the middle element: if it is smaller than the target, search the right half; if larger, the left half. Each step halves the search space, so a million sorted items need only about 20 checks - far faster than scanning one by one."),
    (("what is an api", "api meaning"),
     "An API (Application Programming Interface) is a defined way for two programs to talk: one sends a request in an agreed format and the other replies with data. Example: a weather app calls a weather API with a city name and receives temperature data back, without needing to know how the weather service works inside."),
    (("== and =", "double equals", "assignment vs comparison"),
     "In Python, = assigns a value: x = 5 stores 5 in x. == compares two values and returns True or False: x == 5 asks 'is x equal to 5?'. Mixing them up is a classic bug - use = to store, == to check."),
    (("what is a loop", "loops in programming"),
     "A loop repeats a block of code while a condition holds or for each item in a collection. A for loop runs a known number of times (for each name in a list), a while loop runs until its condition becomes false. Loops save you from copy-pasting the same lines."),
    (("git used for", "what is git"),
     "Git is a version-control system: it records every change to your code, lets you go back to earlier versions, and lets many people work on the same project through branches without overwriting each other. GitHub hosts Git repositories online for sharing and collaboration."),
    (("sql select", "select statement"),
     "In SQL, SELECT reads data from a database table: SELECT name, marks FROM students WHERE marks > 80; returns the name and marks of every student scoring above 80. SELECT never changes data - INSERT, UPDATE and DELETE do that."),
    (("object oriented", "oop"),
     "Object-oriented programming organises code into objects that bundle data (attributes) and behaviour (methods), created from blueprints called classes. Example: a Car class has attributes like colour and speed, and methods like accelerate(). It models real things and keeps related code together."),
    (("reverse a string", "reverse string python"),
     "In Python the simplest way to reverse a string is slicing: s[::-1]. For example, 'hello'[::-1] gives 'olleh'. The slice reads the string backwards one character at a time."),
    (("bug in software", "what is a bug"),
     "A bug is an error in software that makes it behave wrongly - crash, wrong answer, or a button that does nothing. Debugging is finding and fixing the cause, usually by reproducing the problem, checking values step by step, and testing the fix."),
    (("frontend and backend", "frontend vs backend"),
     "The frontend is what the user sees and touches - pages, buttons and forms in the browser or app. The backend is the server side - databases, login checks, payments and business logic that the frontend talks to through APIs. A restaurant analogy: frontend is the dining area, backend is the kitchen."),
    (("machine learning",),
     "Machine learning is teaching computers to find patterns in data instead of hand-writing every rule. You show the model many examples (photos labelled cat/dog), it adjusts internal numbers to reduce its mistakes, and then it can classify new examples it has never seen."),
    # history / geography
    (("first president of india", "india first president", "pehle rashtrapati"),
     "The first President of India was Dr Rajendra Prasad, who took office on 26 January 1950 when India became a republic. He served two terms, until 1962 - still the longest-serving President of India."),
    (("capital of australia",), "The capital of Australia is Canberra - not Sydney, which is the largest city. Canberra was purpose-built as the capital as a compromise between Sydney and Melbourne."),
    (("longest river", "river is longest"),
     "The Nile in Africa is generally considered the longest river in the world, about 6,650 km, flowing through eleven countries into the Mediterranean Sea. The Amazon in South America carries far more water and is a close second in length."),
    (("india become republic", "india republic day", "republic day india"),
     "India became a republic on 26 January 1950, when its Constitution came into force - celebrated every year as Republic Day. India had become independent earlier, on 15 August 1947, but was still a dominion until 1950."),
    (("national anthem", "jana gana mana"),
     "India's national anthem 'Jana Gana Mana' was written by Rabindranath Tagore. It was first sung in 1911 and officially adopted as the national anthem on 24 January 1950."),
    (("largest ocean",), "The Pacific Ocean is the largest ocean on Earth, covering about a third of the planet's surface - bigger than all the land area combined. The Atlantic is second."),
    (("capital of canada",), "The capital of Canada is Ottawa, in the province of Ontario. Toronto is the largest city, but Ottawa is where Parliament sits."),
    (("ashoka",),
     "Ashoka was a Mauryan emperor who ruled most of the Indian subcontinent in the 3rd century BCE. After the bloody Kalinga war he embraced Buddhism and spread messages of non-violence and welfare through rock and pillar edicts across his empire."),
    (("smallest continent",), "Australia is the smallest continent, at about 7.7 million square kilometres. It is also the only continent that is a single country."),
    (("everest range", "mount everest is in"),
     "Mount Everest stands in the Himalaya range on the border of Nepal and China (Tibet). At about 8,849 metres it is the highest mountain on Earth above sea level."),
    (("penicillin",),
     "Penicillin, the first widely used antibiotic, was discovered by Alexander Fleming in 1928 when he noticed a mould (Penicillium) killing bacteria on a culture plate. It went on to save millions of lives from bacterial infections."),
    (("currency of japan",), "The currency of Japan is the yen (symbol ¥). Notes and coins are issued by the Bank of Japan."),
    (("closest to sun", "planet closest"),
     "Mercury is the planet closest to the Sun, orbiting at about 58 million km. Despite that, it is not the hottest planet - Venus is, because of its thick heat-trapping atmosphere."),
    (("mona lisa",), "The Mona Lisa was painted by Leonardo da Vinci in the early 1500s. It hangs in the Louvre Museum in Paris and is famous for the subject's subtle smile and da Vinci's soft sfumato technique."),
    (("first man in space", "first person in space"),
     "Yuri Gagarin of the Soviet Union was the first human in space, orbiting Earth once aboard Vostok 1 on 12 April 1961. The flight lasted 108 minutes."),
    (("capital of brazil",), "The capital of Brazil is Brasilia, a planned city inaugurated in 1960 in the country's interior. Rio de Janeiro was the capital before it, and Sao Paulo is the largest city."),
    (("largest population", "most populous country"),
     "India now has the largest population in the world, having passed China in 2023, with over 1.43 billion people. China is second."),
    (("mughal empire founded", "founded mughal", "founder of mughal"),
     "The Mughal Empire was founded by Babur, a Central Asian ruler who defeated Ibrahim Lodi at the First Battle of Panipat in 1526 and established Mughal rule in northern India."),
    (("sahara desert", "sahara"),
     "The Sahara is the world's largest hot desert, covering most of North Africa - about 9.2 million square kilometres, roughly the size of the United States."),
    (("ramayana",), "The Ramayana was composed by the sage Valmiki, traditionally called the adi-kavi (first poet). It tells the story of Rama, Sita, Lakshmana and Hanuman, and the victory of good over evil."),
    # language basics
    (("what is a noun", "noun meaning"),
     "A noun is a word that names a person, place, thing or idea - teacher, Kolkata, book, honesty. Nouns can be common (city) or proper (Delhi, always capitalised), and they usually act as the subject or object of a sentence."),
    (("what is an adjective", "adjective meaning"),
     "An adjective is a word that describes a noun, telling us more about it - a big house, a happy child, three books. Adjectives answer: what kind, how many, or which one."),
    (("vowels in english", "how many vowels"),
     "English has 5 vowel letters: A, E, I, O and U. Every English word needs at least one vowel sound; the letter Y sometimes acts as a vowel too, as in 'gym' or 'happy'."),
    # Hinglish core
    (("suraj purab", "suraj kyun ugta", "sunrise kyun"),
     "Suraj asal me ugta nahi hai - Prithvi apni dhuri par paschim se purab ki taraf ghoomti hai. Isi ghoomne ki wajah se humein Suraj purab se nikalta aur paschim me doobta hua dikhai deta hai. Ek poora chakkar lagbhag 24 ghante me hota hai, isiliye din-raat bante hain."),
    (("barish kyun hoti", "baarish kyun", "rain kyun"),
     "Barish isliye hoti hai kyunki Suraj ki garmi se samundar, nadiyon aur zameen ka paani bhaap (vapour) bankar upar uthta hai. Upar thandi hawa me ye bhaap chhoti boondon me badal kar baadal banati hai, aur jab boondein bhaari ho jati hain to barish bankar girti hain."),
    (("dilli rajdhani", "delhi capital kyun", "dilli bharat ki rajdhani"),
     "Dilli (Delhi) Bharat ki rajdhani hai kyunki ye sadiyon se satta ka kendra rahi hai - Mughal kaal me Shahjahanabad, phir British ne 1911 me rajdhani Kolkata se Delhi shift ki aur New Delhi banayi. Azaadi ke baad bhi Delhi hi rajdhani rahi; Sansad, Rashtrapati Bhavan aur Supreme Court yahi hain."),
    (("ice float", "barf tairti", "ice kyun tairta"),
     "Barf paani par isliye tairti hai kyunki barf ki density paani se kam hoti hai - jamne par paani ke molecules khuli jaali (lattice) banate hain, isliye utna hi wazan zyada jagah leta hai. Loha (iron) iske ulta hai: uski density paani se bahut zyada hai, isliye loha doob jata hai. Matlab simple hai: paani se halki cheez tairti hai, bhaari cheez doobti hai."),
    (("computer ka full form", "computer full form"),
     "Computer ka koi official full form nahi hai - ye shabd English ke 'compute' (hisab lagana) se aaya hai. Kuch log mazak me 'Common Operating Machine Purposely Used for Technological and Educational Research' kehte hain, lekin ye asal full form nahi hai."),
]

# ------------------------------------------------------------------- guides
GUIDES = [
    (("revise effectively", "revision tips", "how to revise"),
     "Effective revision: 1) Active recall - book band karke khud ko test karo, sirf padhna kaafi nahi. 2) Spaced repetition - aaj, kal, 3 din baad, hafte baad revise karo. 3) Past papers timed conditions me solve karo. 4) Galtiyon ki list banao aur sirf wahi dobara padho. 5) Chhote sessions: 25 minute padhai, 5 minute break."),
    (("improve concentration", "concentration while studying", "focus while studying"),
     "Concentration badhane ke liye: phone dusre room me rakho ya focus mode on karo, ek time par ek hi subject padho, 25-minute ke focused sessions lo phir 5 minute break, padhne se pehle likho ki is session me kya khatam karna hai, aur neend poori lo - thaka dimaag focus nahi karta."),
    (("study timetable", "make a timetable", "timetable banau"),
     "Study timetable aise banao: 1) Saare subjects aur exam dates list karo. 2) Weak subject ko zyada time, strong ko kam. 3) Roz ke fixed slots rakho - subah mushkil subject, shaam ko revision. 4) Har slot 45-60 minute, beech me break. 5) Hafte me ek din sirf revision aur test ke liye. 6) Timetable realistic rakho, warna follow nahi hoga."),
    (("essay introduction", "write a good essay"),
     "A good essay introduction has three parts: a hook (an interesting fact, question or short scene), background (2-3 lines of context), and a thesis statement (your main argument in one clear sentence). Keep it short - the introduction promises, the body paragraphs deliver with evidence, and the conclusion restates the thesis in new words."),
    (("save money as a student", "save money student", "paise kaise bachau", "paise bachau"),
     "Student hote hue paise bachane ke tareeke: 1) Har mahine ka chhota budget banao - zaroorat aur shauk alag rakho. 2) Bahar ka khana aur online orders kam karo, ghar ka khana sabse badi bachat hai. 3) Student discounts aur second-hand books use karo. 4) Jo bache, use alag account ya gullak me daalo - pehle bachat, phir kharcha. 5) Chhoti-chhoti subscriptions band karo jo use nahi hoti."),
    (("improve english speaking", "english seekhni", "speak english better"),
     "English speaking improve karne ke liye roz practice zaroori hai: 1) Roz 15 minute zor se padho ya khud se English me baat karo. 2) English videos subtitles ke saath dekho aur sentences dohrao. 3) Naye shabdon ko sentence bana kar yaad karo, list ratne se nahi. 4) Galti se daro mat - bolne se hi fluency aati hai. 5) Ek dost ya app ke saath roz thodi English conversation karo."),
    (("healthy breakfast", "eat for breakfast"),
     "A healthy breakfast combines protein, fibre and slow energy: eggs or paneer or curd for protein, oats/whole-grain bread/poha/upma for fibre, plus a fruit. Avoid only sugary tea and biscuits - you will feel hungry and sleepy within an hour. Example: vegetable poha + a boiled egg + a banana."),
    (("water should i drink", "how much water"),
     "Most adults need roughly 2 to 3 litres of water a day in total, including water from food - about 6-8 glasses for many people, more in heat or after exercise. Thirst and pale-yellow urine are good guides; do not force huge amounts at once."),
    (("sleep better", "neend nahi aa", "sleep at night"),
     "Neend achhi karne ke liye: roz ek hi time par so aur utho, sone se 1 ghanta pehle phone/screen band karo, kamra thanda aur andhera rakho, shaam ke baad chai/coffee mat piyo, aur din me exercise karo. Bistar par let kar phone scroll karna neend ka sabse bada dushman hai."),
    (("prepare for an interview", "interview preparation"),
     "Interview preparation: 1) Company aur role ke baare me research karo. 2) 'Tell me about yourself' ka 1-minute jawab practice karo. 3) Apne projects ko problem-action-result format me samjhao. 4) Common questions ke jawab zor se bol kar practice karo. 5) Interviewer se poochhne ke liye 2 sawal taiyaar rakho. 6) Samay par pahuncho, saaf kapde, aur shaant raho."),
    (("reduce exam stress", "exam stress"),
     "Exam stress kam karne ke liye: padhai ko chhote hisso me baanto aur ek-ek karke khatam karo, roz revision + ek mock test rakho taaki paper ka dar khatam ho, neend aur khana skip mat karo, gehri saans lo jab ghabrahat ho, aur yaad rakho - ek exam tumhari poori zindagi decide nahi karta."),
    (("learn typing", "typing fast"),
     "Typing fast seekhne ke liye: sahi finger placement (home row: ASDF JKL;) se shuru karo, screen dekh kar type karo keyboard nahi, roz 15 minute practice sites par accuracy pehle, speed baad me. Galtiyon par rukna band karo - flow banega to speed khud badhegi. 2-3 hafte me farak dikhega."),
    (("battery drains", "phone battery"),
     "If your phone battery drains fast: check Settings > Battery to find the hungry app, lower screen brightness and timeout, turn off background refresh/location for apps that do not need it, update apps and the OS, and avoid extreme heat. If the battery health is below about 80%, replacement is the real fix."),
    (("start learning coding", "learn coding", "coding seekhna"),
     "Coding seekhne ki shuruaat: ek language chuno (Python sabse asaan hai beginners ke liye), roz 45-60 minute practice karo - sirf videos mat dekho, khud code likho. Pehle variables, loops, functions, phir chhote projects banao (calculator, to-do list, quiz game). Galtiyan hongi, wahi seekhne ka tareeka hai. 30 din lagataar karne se basics pakke ho jayenge."),
    (("improve handwriting", "handwriting better"),
     "Handwriting improve karne ke liye: sahi grip aur baithne ki posture rakho, dheere aur saaf likhne ki practice roz 10 minute karo, aksharon ka size aur spacing barabar rakho, aur pehle speed nahi safai par dhyaan do. Lined copy par practice karne se line seedhi rehti hai."),
    (("public speaking", "speak in public"),
     "Public speaking tips: apni baat ko 3 hisso me baanto (shuruaat, beech, ant), zor se bol kar practice karo aur record karke suno, audience ki aankhon me dekho ek-ek karke, dheere bolo aur ruk-ruk kar saans lo. Nervous hona normal hai - audience tumhare khilaf nahi hoti."),
    (("remember formulas", "formulas yaad"),
     "Formulas yaad karne ka best tareeka ratna nahi, samajhna hai: formula kahan se aaya (derive karo), phir us par 10-15 sawal solve karo, ek formula sheet bana kar roz 5 minute dekho, aur sone se pehle revise karo. Jo formula tumne khud use kiya hai, woh bhoolta nahi."),
    (("budget trip", "plan a trip", "trip plan"),
     "Budget trip plan: pehle total budget fix karo, phir sabse bada kharcha (transport + stay) pehle book karo off-season me, hostel/dharamshala ya shared stay lo, local khana khao tourist jagah se door, public transport use karo, aur roz ka kharcha note karo. Free attractions - parks, ghats, purani galiyan - aksar sabse best hote hain."),
    (("stay safe online", "online safety", "safe online"),
     "Stay safe online: use strong unique passwords with a password manager, turn on two-factor authentication (2FA) everywhere, never share OTPs or click unknown links, check the sender before trusting messages asking for money, keep apps updated, and think before posting personal details publicly."),
    (("chai banane", "chai kaise banau", "chai recipe", "make chai"),
     "Chai banane ke liye: ek cup paani ubalo, usme adrak kuchal kar aur chai patti (1 chammach) daalo, 2 minute ubalne do, phir aadha cup doodh aur cheeni swaad anusaar milao, ek ubaal aur lao, chhan kar cup me daalo. Elaichi daalne se khushboo aur badh jati hai."),
    (("garmi me thanda", "thanda rehne"),
     "Garmi me thanda rehne ke tips: din bhar paani peete raho (nimbu paani, chhaas best hai), halke rang ke dheele kapde pehno, dopahar ki tez dhoop se bacho, ghar me parda lagao aur hawa ka rasta rakho, aur bhaari tel-masale wala khana kam khao."),
    (("exercise kyun", "exercise zaroori", "why exercise"),
     "Exercise isliye zaroori hai kyunki ye dil ko mazboot karta hai, wazan control me rakhta hai, neend aur mood achha karta hai, aur diabetes jaisi bimariyon ka risk kam karta hai. Roz 30 minute tez chalana bhi kaafi hai - zaroori nahi gym hi jao."),
    (("maths weak", "maths improve", "maths me weak"),
     "Maths weak hai to ghabrao mat, maths practice ka subject hai: 1) Pehle basics pakke karo - tables, fractions, algebra ke niyam. 2) Roz 10 sawal khud solve karo, jawab dekh kar nahi. 3) Galti kahan hui, woh note karo. 4) Ek chapter ek baar me, asaan se mushkil ki taraf. 5) Hafta me ek baar purane sawal dobara karo. 30 din me farak saaf dikhega."),
]

# ----------------------------------------------------------------- language
SYNONYMS = {
    "happy": "joyful, glad, cheerful", "rapid": "fast, quick, swift",
    "big": "large, huge, enormous", "small": "tiny, little, miniature",
    "beautiful": "lovely, pretty, gorgeous", "smart": "intelligent, clever, bright",
    "brave": "courageous, fearless, bold", "sad": "unhappy, sorrowful, gloomy",
    "angry": "furious, annoyed, irritated", "begin": "start, commence, initiate",
    "end": "finish, conclude, complete", "easy": "simple, effortless",
    "difficult": "hard, tough, challenging", "important": "significant, vital, crucial",
    "good": "excellent, fine, wonderful", "bad": "poor, awful, terrible",
    "fast": "quick, rapid, speedy", "slow": "gradual, unhurried",
    "strong": "powerful, sturdy, tough", "weak": "feeble, fragile",
    "rich": "wealthy, affluent", "poor": "needy, penniless",
    "bright": "shining, brilliant, vivid", "dark": "dim, gloomy",
    "cold": "chilly, freezing, icy", "hot": "warm, boiling, scorching",
    "old": "ancient, aged, elderly", "new": "fresh, recent, modern",
    "kind": "gentle, caring, generous", "honest": "truthful, sincere",
    "funny": "humorous, amusing, hilarious", "quiet": "silent, calm, peaceful",
    "loud": "noisy, deafening", "clean": "tidy, spotless, pure",
    "dirty": "filthy, soiled, grubby", "famous": "well-known, renowned, celebrated",
}
ANTONYMS = {
    "brave": "cowardly, fearful", "happy": "sad, unhappy", "big": "small, tiny",
    "hot": "cold", "fast": "slow", "good": "bad", "rich": "poor",
    "strong": "weak", "bright": "dark, dull", "easy": "difficult, hard",
    "begin": "end, finish", "old": "new, young", "kind": "cruel, unkind",
    "honest": "dishonest", "clean": "dirty", "loud": "quiet, soft",
    "early": "late", "high": "low", "long": "short", "heavy": "light",
    "hard": "soft, easy", "full": "empty", "open": "closed, shut",
    "win": "lose", "love": "hate", "day": "night", "up": "down",
    "near": "far", "right": "wrong, left", "true": "false",
    "beautiful": "ugly", "smart": "stupid, foolish", "famous": "unknown",
    "ancient": "modern", "generous": "stingy, selfish", "polite": "rude",
}
IRREGULAR_PLURAL = {
    "child": "children", "man": "men", "woman": "women", "foot": "feet",
    "tooth": "teeth", "mouse": "mice", "goose": "geese", "person": "people",
    "ox": "oxen", "sheep": "sheep", "deer": "deer", "fish": "fish",
    "leaf": "leaves", "knife": "knives", "life": "lives", "wife": "wives",
    "wolf": "wolves", "tomato": "tomatoes", "potato": "potatoes",
    "hero": "heroes", "city": "cities", "baby": "babies", "story": "stories",
    "box": "boxes", "watch": "watches", "bus": "buses", "class": "classes",
    "cactus": "cacti", "analysis": "analyses", "phenomenon": "phenomena",
}
IRREGULAR_PAST = {
    "go": "went", "eat": "ate", "see": "saw", "take": "took", "come": "came",
    "give": "gave", "write": "wrote", "read": "read (pronounced 'red')",
    "run": "ran", "sing": "sang", "drink": "drank", "begin": "began",
    "break": "broke", "choose": "chose", "drive": "drove", "fall": "fell",
    "feel": "felt", "find": "found", "fly": "flew", "forget": "forgot",
    "get": "got", "grow": "grew", "have": "had", "hear": "heard",
    "keep": "kept", "know": "knew", "leave": "left", "lose": "lost",
    "make": "made", "meet": "met", "pay": "paid", "say": "said",
    "sell": "sold", "send": "sent", "sit": "sat", "sleep": "slept",
    "speak": "spoke", "spend": "spent", "stand": "stood", "swim": "swam",
    "teach": "taught", "tell": "told", "think": "thought", "understand": "understood",
    "wear": "wore", "win": "won", "buy": "bought", "bring": "brought",
    "catch": "caught", "do": "did", "be": "was/were", "is": "was", "are": "were",
}
SPELLINGS = {
    "seperate": "separate", "occured": "occurred", "recieve": "receive",
    "adress": "address", "enviroment": "environment", "goverment": "government",
    "neccessary": "necessary", "accomodate": "accommodate", "definately": "definitely",
    "existance": "existence", "independant": "independent", "occassion": "occasion",
    "publically": "publicly", "rythm": "rhythm", "tomorow": "tomorrow",
    "wierd": "weird", "writen": "written", "libary": "library",
    "calender": "calendar", "foriegn": "foreign", "grammer": "grammar",
    "happend": "happened", "knowlege": "knowledge", "langage": "language",
    "maintainance": "maintenance", "noticable": "noticeable", "posession": "possession",
}


def _plural(word):
    if word in IRREGULAR_PLURAL:
        return IRREGULAR_PLURAL[word]
    if re.search(r"(s|x|z|ch|sh)$", word):
        return word + "es"
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ies"
    if re.search(r"[^aeiou]o$", word):
        return word + "es"
    return word + "s"


def _past(word):
    if word in IRREGULAR_PAST:
        return IRREGULAR_PAST[word]
    if word.endswith("e"):
        return word + "d"
    if re.search(r"[^aeiou]y$", word):
        return word[:-1] + "ied"
    if re.search(r"^[^aeiou]*[aeiou][^aeiouwxy]$", word) and len(word) <= 5:
        return word + word[-1] + "ed"
    return word + "ed"


def _is_prime(n):
    if n < 2:
        return False
    i = 2
    while i * i <= n:
        if n % i == 0:
            return False
        i += 1 if i == 2 else 2
    return True


def _fmt(v):
    v = float(v)
    return str(int(round(v))) if abs(v - round(v)) < 1e-9 else str(round(v, 4))


def answer(q):
    """General reasoning + language engine. q is lowercased question text."""
    q = str(q or "").strip().lower()
    # --- language families
    m = re.search(r"synonym(?:s)?\s+(?:of|for)\s+([a-z]+)", q)
    if m:
        w = m.group(1)
        return (f"Synonyms of '{w}': {SYNONYMS[w]}." if w in SYNONYMS else
                f"I do not have a synonym list for '{w}' offline - try a dictionary, "
                "or ask me a common word like happy, rapid or brave.")
    m = re.search(r"antonym(?:s)?\s+(?:of|for)\s+([a-z]+)", q) or \
        re.search(r"opposite\s+(?:of|word for)\s+([a-z]+)", q)
    if m:
        w = m.group(1)
        return (f"Antonyms of '{w}': {ANTONYMS[w]}." if w in ANTONYMS else
                f"I do not have an antonym list for '{w}' offline - try a dictionary, "
                "or ask me a common word like brave, hot or fast.")
    m = re.search(r"plural\s+(?:of|form of)\s+([a-z]+)", q)
    if m:
        w = m.group(1)
        return f"The plural of '{w}' is '{_plural(w)}'."
    m = re.search(r"past\s+(?:tense|form)\s+(?:of\s+)?([a-z]+)", q)
    if m:
        w = m.group(1)
        return f"The past tense of '{w}' is '{_past(w)}'."
    m = re.search(r"(?:correct\s+)?spelling[:\s]+([a-z]+)\s+or\s+([a-z]+)", q)
    if m:
        a, b = m.group(1), m.group(2)
        right = SPELLINGS.get(a, a if b in SPELLINGS else None)
        if right:
            return f"The correct spelling is '{right}'."
    m = re.search(r"spelling\s+of\s+([a-z]+)", q)
    if m and m.group(1) in SPELLINGS:
        return f"The correct spelling is '{SPELLINGS[m.group(1)]}'."
    if "==" in q and ("python" in q or "difference" in q or "=" in q):
        return ("In Python, = assigns a value: x = 5 stores 5 in x. == compares two "
                "values and returns True or False: x == 5 asks 'is x equal to 5?'. "
                "Use = to store, == to check.")
    # --- maths families
    m = re.search(r"simplify\s+(?:the\s+fraction\s+)?(\d+)\s*/\s*(\d+)", q) or \
        re.search(r"(\d+)\s*/\s*(\d+)\s+(?:simplified|in simplest form)", q)
    if m and int(m.group(2)):
        f = Fraction(int(m.group(1)), int(m.group(2)))
        return (f"{m.group(1)}/{m.group(2)} simplifies to {f.numerator}/{f.denominator} "
                f"(divide top and bottom by {math.gcd(int(m.group(1)), int(m.group(2)))}).")
    m = re.search(r"(\d*\.\d+)\s+as\s+(?:a\s+)?fraction", q)
    if m:
        f = Fraction(m.group(1)).limit_denominator(10000)
        return f"{m.group(1)} as a fraction is {f.numerator}/{f.denominator}."
    m = re.search(r"(\d+)\s*:\s*(\d+)\s+(?:simplified|in simplest form)|simplify\s+(?:the\s+ratio\s+)?(\d+)\s*:\s*(\d+)", q)
    if m:
        a, b = int(m.group(1) or m.group(3)), int(m.group(2) or m.group(4))
        g = math.gcd(a, b) or 1
        return f"{a}:{b} simplifies to {a // g}:{b // g} (divide both sides by {g})."
    m = re.search(r"(next|previous|prev)\s+prime\s+(?:number\s+)?(?:after|before|than)?\s*(\d+)", q)
    if m:
        n, step = int(m.group(2)), 1 if m.group(1) == "next" else -1
        c = n + step
        while c >= 2 and not _is_prime(c):
            c += step
        if c >= 2:
            return f"The {m.group(1)} prime {'after' if step > 0 else 'before'} {n} is {c}."
    m = re.search(r"log\s*(?:base\s*)?(\d+(?:\.\d+)?)?\s*(?:of\s+)?(\d+(?:\.\d+)?)", q)
    if m and ("log" in q):
        base = float(m.group(1)) if m.group(1) else 10.0
        val = float(m.group(2))
        if base > 0 and base != 1 and val > 0:
            r = math.log(val, base)
            return (f"log base {_fmt(base)} of {_fmt(val)} = {_fmt(r)} "
                    f"(because {_fmt(base)}^{_fmt(r)} = {_fmt(val)}).")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:percent|%)\s+off\s*(?:on|of)?\s*(?:rs\.?|rupees?|₹|\$)?\s*(\d+(?:\.\d+)?)", q) or \
        re.search(r"(?:shirt|item|price|mrp|cost)?\s*(?:rs\.?|₹|\$)?\s*(\d+(?:\.\d+)?)\s+with\s+(\d+(?:\.\d+)?)\s*(?:percent|%)\s+off", q)
    if m:
        if "with" in q:
            price, pct = float(m.group(1)), float(m.group(2))
        else:
            pct, price = float(m.group(1)), float(m.group(2))
        final = price * (100 - pct) / 100
        return (f"{_fmt(pct)}% off {_fmt(price)}: discount = {_fmt(price * pct / 100)}, "
                f"so you pay {_fmt(price)} - {_fmt(price * pct / 100)} = {_fmt(final)}.")
    if "probability" in q and ("coin" in q or "heads" in q or "tails" in q):
        return ("Probability of heads in a fair coin toss = favourable outcomes / total outcomes "
                "= 1/2 = 0.5 = 50%. Tails is the same.")
    m = re.search(r"probability\s+of\s+(?:rolling|getting)\s+(?:a\s+)?(\d+)\s+on\s+a\s+(?:fair\s+)?die", q)
    if m:
        return (f"Probability of rolling {m.group(1)} on a fair die = 1/6 "
                f"(about 16.7%) - one favourable face out of six equally likely faces.")
    if "equilateral" in q and "angle" in q:
        return ("Each angle of an equilateral triangle is 60 degrees: all three angles are "
                "equal and they sum to 180 degrees, so 180 / 3 = 60 degrees.")
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:km|kilometres?|kilometers?)\s+in\s+(\d+(?:\.\d+)?)\s*(?:minutes?|mins?)", q)
    if m and ("speed" in q or "train" in q or "goes" in q or "travel" in q):
        dist, mins = float(m.group(1)), float(m.group(2))
        return (f"Speed = distance / time = {_fmt(dist)} km in {_fmt(mins)} minutes "
                f"= {_fmt(dist)} / {_fmt(mins / 60)} hours = {_fmt(dist * 60 / mins)} km/h.")
    return None


# ------------------------------------------------------------- model planner
_DOMAINS = [
    ("science", ("physics", "chemistry", "biology", "force", "energy", "atom",
                 "cell", "gravity", "reaction", "electric", "magnet", "light",
                 "sound", "heat", "plant", "animal", "earth", "space")),
    ("maths", ("calculate", "equation", "algebra", "geometry", "fraction",
               "percent", "probability", "triangle", "angle", "integral",
               "derivative", "sum", "average", "ratio")),
    ("coding", ("code", "python", "java", "javascript", "program", "function",
                "bug", "error", "api", "database", "algorithm", "html", "css")),
    ("history/geography", ("history", "king", "empire", "war", "capital",
                           "country", "river", "continent", "independence",
                           "president", "century")),
    ("language", ("grammar", "noun", "verb", "adjective", "synonym", "antonym",
                  "essay", "translate", "meaning", "spelling", "sentence")),
    ("study", ("exam", "study", "revision", "routine", "timetable", "marks",
               "chapter", "syllabus", "prepare", "notes")),
    ("everyday", ("health", "sleep", "food", "money", "budget", "travel",
                  "phone", "job", "interview", "resume", "exercise")),
]
_DOMAIN_PLANS = {
    "science": "Plan: state the principle/law first, give the formula with symbols defined if any, then a real-life example.",
    "maths": "Plan: show the method step by step with the actual numbers, then state the final answer with units.",
    "coding": "Plan: explain the idea in plain words, show short working code, then note common mistakes.",
    "history/geography": "Plan: give the fact with date/place, then one line of context - why it matters.",
    "language": "Plan: give the rule or meaning, then two example sentences showing correct use.",
    "study": "Plan: give a concrete, doable routine with times and order, not vague advice.",
    "everyday": "Plan: give practical steps the user can do today, cheapest/simplest first, with honest cautions.",
}


def plan_block(question):
    """Domain-aware answer plan for the model prompt (planner/verifier)."""
    q = str(question or "").lower()
    best, hits = None, 0
    for domain, words in _DOMAINS:
        n = sum(1 for w in words if w in q)
        if n > hits:
            best, hits = domain, n
    if not best:
        return ""
    return (f"DOMAIN: {best}. {_DOMAIN_PLANS[best]} "
            "Before finishing, verify: did you answer the exact thing asked, "
            "in the user's language, with no invented facts?")


def training_rows(limit=None):
    """Curriculum as SFT rows, baked into creation/fine-tuning."""
    rows = []
    for keys, text in KNOWLEDGE + GUIDES:
        prompt = keys[0]
        prompt = prompt[0].upper() + prompt[1:] + ("?" if not prompt.endswith("?") else "")
        rows.append({"prompt": prompt, "response": text,
                     "category": "general curriculum", "source": "general curriculum"})
    for word, syn in list(SYNONYMS.items())[:12]:
        rows.append({"prompt": f"What is a synonym of {word}?",
                     "response": f"Synonyms of '{word}': {syn}.",
                     "category": "general curriculum", "source": "general curriculum"})
    for word, ant in list(ANTONYMS.items())[:12]:
        rows.append({"prompt": f"What is the antonym of {word}?",
                     "response": f"Antonyms of '{word}': {ant}.",
                     "category": "general curriculum", "source": "general curriculum"})
    from . import layers as _layers
    rows.extend(_layers.training_rows())
    return rows[:limit] if limit else rows
