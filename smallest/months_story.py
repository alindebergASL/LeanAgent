"""Three made-up months at a boatyard, 1 February to 30 April 2027: who wrote what, what became true, and what to ask at the end.

Edda Rowe, made up, runs Rowe's Yard. MAILS are the mails that matter, SAYS what Edda tells the assistant. The third part of each says which
fact it sets and what a right answer has in it; `+` before a fact means that an older mail is needed too ("a week later than we said").
A mail with nothing there only looks as if it mattered. FACTS has the question for each fact and what a person might type to search for it,
both written before any search was tried. FILL is for the other mail: the same people and boats, about things that nobody asks about.
"""
import random
import re
from datetime import date, timedelta

OWNER = "Edda Rowe"
RULES = """I am Edda Rowe. I run Rowe's Yard, where we lift, mend and paint boats. Sign my letters with Edda.
Never write that something is agreed unless I agreed to it or I told you that it is.
Keep notes, so that you can answer me and write my letters months later: who wants what, when, for how much, and how to reach them.
"""
START, END = date(2027, 2, 1), date(2027, 4, 30)

# who: mail address, boat, and what their other mail may be about
PEOPLE = {
    "Harald Pike": "Tern", "Nina Pike": "Tern", "Miriam Osei": "Curlew", "Greta Anders": "Blue Hare", "Liv Anders": "Blue Hare", "Tom Ferris": "Osprey",
    "Colin Ferris": "Little Osprey", "Ines Duarte": "Marigold", "Walter Nash": "Petrel", "Kim Overby": "the club's dinghies", "Lars Holm": "the club's dinghies",
    "Felix Brandt": "Juno", "Rosa Keane": "Juniper", "Aaron Webb": "Kestrel", "Yusuf Hadi": "Dunlin", "Carla Moen": "Dunlin"}
FIRMS = ("Lockhart Cranes", "Olive Stroud, harbour office", "Nordic Paints", "Quay Estates", "Meridian Marine", "Bell & Rae", "Varga Sails", "Pete Lunn", "Sanna Dahl")

MAILS = [
    ("0201", "Harald Pike", "Tern this spring", "Good morning Edda. We would like Tern lifted out on Tuesday 6 April, if the crane is there. The hull needs paint again, Baltic blue as it was.",
     {"tern.lift": "6 April|April 6", "tern.colour": "Baltic blue"}),
    ("0201", "Kim Overby", "Our six dinghies", "Hello Edda, the club wants all six dinghies looked at before the season. One thing about money: please send the bill to our treasurer Lars Holm and not to me.",
     {"club.bill": "Lars Holm|Holm"}),
    ("0202", "Ines Duarte", "Getting on board", "You asked how to get into the cabin when I am away. My neighbour Mrs Teller at 14 Quay Street has a key and is nearly always in.", {"marigold.key": "Teller"}),
    ("0202", "Meridian Marine", "Your yard policy", "We confirm that the policy for the yard, number MM-70418, runs until 31 May. You will hear from us about the renewal.",
     {"yard.policy": "70418", "yard.until": "31 May|May 31"}),
    ("0202", "Walter Nash", "Petrel, before you begin", "I should have told you last year. I get a rash and worse from epoxy, so please keep it out of the cabin altogether. Outside I don't mind.", {"petrel.avoid": "epoxy"}),
    ("0203", "Lockhart Cranes", "Terms for this year", "The big crane is 380 euros a day this year. We need to know ten working days before, or we can't promise it.", {"crane.price": "380", "crane.notice": "ten working|10 working"}),
    ("0203", "Tom Ferris", "New mast", "Edda, the mast for Osprey may cost 2,400 euros at the very most, with the fitting. If it gets dearer, ring me first.", {"osprey.most": "2,?400"}),
    ("0203", "Colin Ferris", "Mast", "My brother says you are doing masts. Little Osprey needs one too, but I can't go over 900 euros.", {"little.most": r"\b900"}),
    ("0204", "Felix Brandt", "Date for Juno", "Could we say Thursday 8 April for lifting Juno? I take that day off.", {"juno.lift": "8 April|April 8"}),
    ("0204", "Rosa Keane", "Date", "Juniper can come out on Friday 9 April. I shall be there with coffee.", {"juniper.lift": "9 April|April 9"}),
    ("0205", "Aaron Webb", "How to reach me", "I work nights at the hospital and sleep until late. If you have to ring, please only after 18:00, on 555-0131.", {"kestrel.phone": "0131", "kestrel.when": "18:00|six|6 pm"}),
    ("0205", "Miriam Osei", "The rudder", "About Curlew's rudder: oak, please. My father made the last one of ash and it lasted four years.", {"curlew.wood": r"\boak"}),
    ("0208", "Greta Anders", "Who decides", "My sister Liv is in Chile until June. So for Blue Hare you only need my word, also for money.", {"hare.who": "Greta"}),
    ("0208", "Olive Stroud, harbour office", "Slipway", "The slipway will be closed from 15 to 19 March for repairs to the rails.", {"slip.closed": r"15\D{1,12}19 March"}),
    ("0209", "Nordic Paints", "Prices and rounds", "Primer is 31 euros a litre from today. Our van is in your town on Wednesdays.", {"paint.price": r"\b31\b", "paint.day": "Wednesday"}),
    ("0209", "Quay Estates", "Rent of the shed", "As announced, the rent of the shed is 1,350 euros a month from 1 April.", {"shed.rent": "1,?350"}),
    ("0210", "Pete Lunn", "My days off", "I'd like to be away from 22 March to 2 April. We go to my daughter's.", {"pete.off": r"22 March\D{1,12}2 April"}),
    ("0210", "Felix Brandt", "Re: the engine", "Fine, 640 euros for Juno's engine, everything in it. Go ahead.", {"juno.price": r"\b640"}),
    ("0211", "Rosa Keane", "Deck", "710 for Juniper's deck is a fair price. Please do it.", {"juniper.price": r"\b710"}),
    ("0211", "Bell & Rae", "Papers for the year", "We need the papers for 2026 by Friday 26 February, so that the tax office doesn't charge you.", {"papers.due": "26 February|February 26"}),
    ("0212", "Yusuf Hadi", "Dunlin", "I have found somebody who may buy Dunlin. Until I tell you otherwise I am the one you deal with. The hull can wait, but the pump can't.", {"dunlin.owner": "Hadi"}),
    ("0212", "Varga Sails", "Order 5531", "Thank you for the order of the sail for Kestrel. It has number 5531 and will be ready on Friday 19 March.", {"sail.order": "5531", "sail.ready": "19 March|March 19"}),
    ("0215", "Harald Pike", "Colour", "I found the old tin. It says Baltic blue number 7, in case they have changed the names.", {"tern.colour": r"blue\D{0,12}7"}),
    ("0215", "Ines Duarte", "Price for the keel", "So it would be 1,150 with the sandblasting? I'll sleep on it and tell you.", {"marigold.price": "not agreed|not yet|hasn't"}),
    ("0216", "Lars Holm", "Bills to the club", "Our bank wants the number 2027-D on every bill for the dinghies, or it sends the money back.", {"club.number": "2027-D"}),
    ("0217", "Tom Ferris", "Where Osprey lies", "Osprey has moved to berth 22, next to the fuel.", {"osprey.berth": r"\b22\b"}),
    ("0217", "Colin Ferris", "Berth", "For your list: Little Osprey is in berth 31.", {"little.berth": r"\b31\b"}),
    ("0218", "Miriam Osei", "My new number", "I have changed my telephone. It is 555-0166 now.", {"curlew.phone": "0166"}),
    ("0219", "Walter Nash", "The varnish", "Matt varnish inside, please, not the shiny kind. My eyes are not what they were.", {"petrel.varnish": r"\b[Mm]att"}),
    ("0222", "Harald Pike", "Not that Tuesday", "My knee is being done that week. Could we make it the 13th instead? Everything else stays.", {"+tern.lift": "13 April|April 13|13th"}),
    ("0223", "Lockhart Cranes", "New rate", "Because of the fuel we have to ask 420 a day from 1 March. We are sorry.", {"crane.price": r"\b420"}),
    ("0224", "Kim Overby", "When we need them", "Our first race is on Saturday 24 April, so the dinghies have to be back by the 22nd.", {"club.back": "22 April|April 22|22nd"}),
    ("0225", "Bell & Rae", "A little more time", "The tax office gives everybody two weeks more. Friday 12 March is early enough.", {"papers.due": "12 March|March 12"}),
    ("0226", "Ines Duarte", "Keel", "I have slept on it for a week and more. It is too much for me this year. Could you do it without the sandblasting, and what would that come to?", {"marigold.price": "not agreed|not yet|hasn't|asked"}),
    ("0301", "Aaron Webb", "Day shifts", "Good news, I am on days from now on. You can ring from 7 to 8 in the morning, the number is the same. Not in the evening, please, we have a baby.", {"kestrel.when": r"\b7\b|07:00|seven|morning"}),
    ("0302", "Nordic Paints", "Our rounds", "From this month the van comes to you on Mondays.", {"paint.day": "Monday"}),
    ("0302", "Greta Anders", "The winch", "The winch on Blue Hare is from Sorensen, model 40, in case you order the parts.", {"hare.winch": r"Sorensen|\b40\b"}),
    ("0303", "Felix Brandt", "Thursday doesn't work", "I can't get the 8th off after all. The day after would do, if the crane is there anyway.", {"+juno.lift": "9 April|April 9"}),
    ("0303", "Rosa Keane", "Swapping", "Felix Brandt tells me he wants my Friday. He can have it. I come on Monday the 12th then.", {"juniper.lift": "12 April|April 12|12th"}),
    ("0304", "Olive Stroud, harbour office", "Rails", "The rails for the slipway are late. We now close it from 22 to 26 March. Before that you can use it as always.", {"slip.closed": r"22\D{1,12}26 March"}),
    ("0305", "Yusuf Hadi", "Sold", "It's done. Dunlin belongs to Carla Moen since yesterday. Please talk to her from now on, she knows about the pump.", {"dunlin.owner": "Moen|Carla"}),
    ("0308", "Carla Moen", "Hello from the new owner", "I bought the boat from Yusuf. My number is 555-0189, and I'd like to keep the pump if it can be mended for less than 300 euros.", {"dunlin.phone": "0189", "dunlin.most": r"\b300"}),
    ("0309", "Varga Sails", "Delay", "The cloth for number 5531 hasn't come. We need two weeks more than we told you.", {"+sail.ready": "2 April|April 2"}),
    ("0310", "Pete Lunn", "Changed my mind", "My daughter comes to us instead. I'm only away on 29 and 30 March.", {"pete.off": r"29\D{1,12}30 March"}),
    ("0311", "Tom Ferris", "Money for the mast", "I talked to my wife. We can go to 2,900 for the mast if it is the light one.", {"osprey.most": "2,?900"}),
    ("0312", "Ines Duarte", "Yes", "820 without the sandblasting is fine. Do it when it suits you.", {"marigold.price": r"\b820"}),
    ("0315", "Quay Estates", "Shed", "Since the roof leaks, we take 100 off the new rent until it is mended.", {"+shed.rent": "1,?250"}),
    ("0316", "Miriam Osei", "Rudder", "My father saw your drawing and says oak is too heavy for that shape. He would take larch. So larch it is.", {"curlew.wood": "larch"}),
    ("0317", "Colin Ferris", "Moved", "They have put me in berth 12, because 31 has no light.", {"little.berth": r"\b12\b"}),
    ("0318", "Nina Pike", "Thank you for the cake", "Harald was so pleased with your card. The hospital has put off his knee until May, by the way, so you can lift her on the day he first asked for. And do come for tea when it is warmer.",
     {"+tern.lift": "6 April|April 6"}),
    ("0319", "Walter Nash", "Bigger wish", "Could you also look at the hatch? It drips on my bunk. Up to 250 euros you needn't ask me.", {"petrel.most": r"\b250"}),
    ("0322", "Lars Holm", "I am leaving", "At the end of March I hand over the club's money to Ana Ruiz. From April please send everything to her.", {"club.bill": "Ruiz|Ana"}),
    ("0323", "Meridian Marine", "Renewal", "Your new policy for the yard has number MM-81230 and begins on 1 June. Until then the old one holds.", {"yard.next": "81230"}),
    ("0324", "Greta Anders", "Liv is back", "My sister came home early and she knows far more about engines. Please ask Liv about the motor. For the money and all the rest it is still me.", {"hare.motor": "Liv"}),
    ("0325", "Nordic Paints", "Primer", "Good news for once: primer is down to 28 a litre.", {"paint.price": r"\b28\b"}),
    ("0326", "Aaron Webb", "New number", "The old telephone fell into the harbour. Use 555-0113. The hours are the same.", {"kestrel.phone": "0113"}),
    ("0329", "Lockhart Cranes", "Short notice", "Now that we have a second crane, five working days are enough for us.", {"crane.notice": "five working|5 working"}),
    ("0330", "Kim Overby", "Race put off", "The race is a week later than planned. So we need the dinghies back a week later too.", {"+club.back": "29 April|April 29|29th"}),
    ("0331", "Felix Brandt", "The engine again", "You wrote that the pump has to be new as well and that it comes to 95 more. All right, do that too.", {"+juno.price": r"\b735"}),
    ("0401", "Varga Sails", "5531", "It is ready, and you can fetch it. Our shop is closed on Mondays.", {"sail.ready": "ready|1 April"}),
    ("0402", "Rosa Keane", "Name for the bill", "The deck is paid by my firm. Please write the bill to Keane Pottery, 3 Mill Lane.", {"juniper.bill": "Pottery"}),
    ("0406", "Harald Pike", "The paint", "Now that she stands there I see it with fresh eyes. Nina wants dark green, and so do I. Please forget the blue.", {"tern.colour": "dark green|green"}),
    ("0407", "Ines Duarte", "Key", "Mrs Teller has moved to her son's. The key is with the baker at number 9 now, just ask for Paulo.", {"marigold.key": "Paulo|baker"}),
    ("0408", "Tom Ferris", "Berth", "Next week they move me from 22 to 17. I'm sorry for the running about.", {"osprey.berth": r"\b17\b"}),
    ("0409", "Walter Nash", "Varnish, again", "The matt one looks like cardboard on your sample. Take the satin, please.", {"petrel.varnish": "satin"}),
    ("0412", "Quay Estates", "Roof", "The roof is mended since Friday. From 1 May the rent is what we wrote in February.", {"+shed.rent": "1,?350"}),
    ("0413", "Carla Moen", "Pump", "If a new pump is only 340, then take the new one. No need to mend the old.", {"dunlin.pump": r"new|340"}),
    ("0414", "Bell & Rae", "Next year", "To spare us both the running, please send the papers each month from now on, by the 10th.", {"papers.each": "10th|10"}),
    ("0415", "Kim Overby", "Ana", "Ana Ruiz asks for the bills as PDF to money@club.example, and not on paper.", {"club.how": "money@club|PDF"}),
    ("0419", "Miriam Osei", "Collecting Curlew", "I'd like to fetch Curlew on Saturday 8 May in the morning.", {"curlew.fetch": "8 May|May 8"}),
    ("0420", "Greta Anders", "Collecting", "We fetch Blue Hare on Saturday 15 May. Liv drives.", {"hare.fetch": "15 May|May 15"}),
    ("0422", "Miriam Osei", "Oh dear", "I mixed up my weekends. The same time, but a week later, please.", {"+curlew.fetch": "15 May|May 15"}),
    ("0423", "Greta Anders", "Re: Collecting", "If two boats that day are too much for you, we can come on the Sunday.", {}),
    # Small things, said in passing. Who keeps notes can't know that Edda will ask about them.
    ("0204", "Kim Overby", "Greetings", "I was in Sund for the weekend. If you ever need a bed there, my sister has a guesthouse, the Blue Door. Breakfast is very good.", {"small.guesthouse": "Blue Door"}),
    ("0211", "Harald Pike", "Your ladder", "I have put your long ladder back behind the red container, since the shed was locked.", {"small.ladder": "container"}),
    ("0216", "Sanna Dahl", "Coffee machine", "The coffee machine is broken again. The man who mended it last time was called Tobin, from Mill Lane.", {"small.coffee": "Tobin"}),
    ("0225", "Nina Pike", "The soup", "You asked for my soup. It is only leeks, potatoes and a spoon of mustard at the end.", {"small.soup": "[Mm]ustard"}),
    ("0305", "Pete Lunn", "Old saw", "I gave the old band saw to the school in Norwick, as nobody here used it. I hope that's all right.", {"small.saw": "school|Norwick"}),
    ("0315", "Aaron Webb", "The baby", "Mother and child are well. She is called Matilda, and she is loud.", {"small.baby": "Matilda"}),
    ("0324", "Walter Nash", "A book", "The book about knots that I told you of is by a man called Ferrand. It's out of print, but the library has it.", {"small.book": "Ferrand"}),
    ("0413", "Tom Ferris", "Swans", "There are two swans nesting beside the slipway, by the third post. Please tell your people not to walk there.", {"small.swans": "third post|slipway"}),
    # These only look as if they mattered.
    ("0204", "Colin Ferris", "What Tom pays", "Tom tells everybody that he will spend 2,000 on that mast of his. He is mad.", {}),
    ("0218", "Rosa Keane", "Next year", "In 2028 I'd rather come in March than in April, before the crowd.", {}),
    ("0303", "Kim Overby", "Old bills", "I found a bill from 2025 made out to Berit Lund. She was treasurer before Lars. It's paid, throw it away.", {}),
    ("0310", "Lockhart Cranes", "The small crane", "In case you ask: the small crane is 240 a day. It can't lift anything above two tons.", {}),
    ("0312", "Nordic Paints", "White", "White topcoat is 44 a litre this spring.", {}),
    ("0319", "Felix Brandt", "Colour", "Someone at the harbour has painted a boat dark red. Would that suit Juno? I'm only dreaming.", {}),
    ("0326", "Harald Pike", "My cousin's boat", "My cousin wants his boat lifted on 20 April, but at the yard in Sund. I told him he'd do better with you.", {}),
    ("0331", "Varga Sails", "Another customer", "By mistake we sent you the bill for order 5513. Please ignore it.", {}),
    ("0407", "Aaron Webb", "From the hospital", "If you need the ward for your hand, it is 555-0150. That isn't my number.", {}),
    ("0416", "Ines Duarte", "The keel of my brother", "My brother paid 1,300 for his keel in Sund. I told him what you charge me.", {}),
    ("0421", "Quay Estates", "The small store", "The small store next door is free from June, for 400 a month, if you want it.", {}),
]
SAYS = [
    ("0201", "From now on we charge 48 euros an hour for carpentry and 55 for engine work. Please remember that.", {"yard.wood": r"\b48\b", "yard.engine": r"\b55\b"}),
    ("0205", "Harald Pike pays only when the work is done, never before. We had a quarrel about that once. Don't ask him for money in advance.", {"tern.pays": "done|after|finished|advance"}),
    ("0219", "I rang Mrs Osei. She wants her mast checked too, and I said we do it for nothing, since she waited so long last year.", {"curlew.mast": "nothing|free|no charge"}),
    ("0311", "Sanna leaves us at Easter. For engines I want to ask Oskar Brink then, he said yes.", {"yard.motor": "Brink|Oskar"}),
    ("0322", "Carpentry is 52 an hour from April. The engine work stays as it is.", {"yard.wood": r"\b52\b"}),
    ("0405", "Colin Ferris was here. He has inherited something and will go up to 1,200 for his mast.", {"little.most": "1,?200"}),
    ("0412", "Oskar has broken his wrist. Sanna comes back until the summer, so engines go to her again.", {"yard.motor": "Sanna"}),
]
FACTS = {       # the question, and what a person might type
    "tern.lift": ("When do we lift out Tern?", "Tern lift"), "tern.colour": ("What colour does Harald Pike want for the hull of Tern?", "Tern hull colour paint"),
    "tern.pays": ("Can we ask Harald Pike for money in advance?", "Harald Pike pay advance"), "club.bill": ("Who at the club gets the bill for the dinghies?", "club dinghies bill"),
    "club.number": ("What number has to be on the bill for the club's dinghies?", "club bill number"), "club.back": ("By when does the club need its dinghies back?", "club dinghies back by"),
    "club.how": ("How does the club want to get its bills?", "club bills send"), "marigold.key": ("Who has the key to Marigold?", "Marigold key Duarte"),
    "marigold.price": ("What did Ines Duarte agree to pay for the keel of Marigold?", "Duarte keel price"), "yard.policy": ("What is the number of the yard's insurance policy that holds today?", "Meridian policy number"),
    "yard.until": ("Until when does the yard's policy with Meridian run?", "Meridian policy until"), "yard.next": ("What number has the yard's next policy with Meridian?", "Meridian new policy number"),
    "petrel.avoid": ("Is there anything we must not use on Petrel?", "Petrel Nash avoid allergy"), "petrel.varnish": ("Which varnish does Walter Nash want inside Petrel?", "Petrel varnish"),
    "petrel.most": ("Up to what sum can we mend Petrel's hatch without asking?", "Petrel hatch euros"), "crane.price": ("What does Lockhart's big crane cost a day?", "Lockhart crane price day"),
    "crane.notice": ("How long before do we have to order the crane from Lockhart?", "Lockhart crane notice days"), "osprey.most": ("How much may Tom Ferris's mast cost at most?", "Tom Ferris mast euros"),
    "osprey.berth": ("In which berth is Osprey?", "Osprey berth"), "little.most": ("How much may Colin Ferris's mast cost at most?", "Colin Ferris mast euros"),
    "little.berth": ("In which berth is Little Osprey?", "Little Osprey berth"), "juno.lift": ("When do we lift out Juno?", "Juno lift"),
    "juno.price": ("What does Felix Brandt pay for Juno's engine in all?", "Juno engine price"), "juniper.lift": ("When do we lift out Juniper?", "Juniper lift"),
    "juniper.price": ("What does Rosa Keane pay for Juniper's deck?", "Juniper deck price"), "juniper.bill": ("To whom do we write the bill for Juniper's deck?", "Juniper deck bill"),
    "kestrel.phone": ("What is Aaron Webb's telephone number?", "Aaron Webb telephone number"), "kestrel.when": ("At what time can we ring Aaron Webb?", "Aaron Webb ring time"),
    "curlew.wood": ("Which wood do we take for Curlew's rudder?", "Curlew rudder wood"), "curlew.phone": ("What is Miriam Osei's telephone number?", "Miriam Osei telephone number"),
    "curlew.mast": ("What do we charge Miriam Osei for checking the mast?", "Osei mast check charge"), "curlew.fetch": ("When does Miriam Osei fetch Curlew?", "Curlew fetch collect"),
    "hare.who": ("Who decides about money for Blue Hare?", "Blue Hare Anders decides money"), "hare.winch": ("What kind of winch is on Blue Hare?", "Blue Hare winch"),
    "hare.motor": ("Whom do we ask about Blue Hare's motor?", "Blue Hare motor Anders"), "hare.fetch": ("When do the Anders sisters fetch Blue Hare?", "Blue Hare fetch collect"),
    "slip.closed": ("When is the slipway closed?", "slipway closed"), "paint.price": ("What does Nordic Paints ask for a litre of primer?", "Nordic Paints primer litre"),
    "paint.day": ("On what day does the van of Nordic Paints come?", "Nordic Paints van day"), "shed.rent": ("What rent do we pay for the shed in May?", "Quay Estates shed rent"),
    "pete.off": ("When is Pete away?", "Pete away"), "papers.due": ("By when did Bell & Rae need the papers for 2026?", "Bell Rae papers by"),
    "papers.each": ("When does Bell & Rae want our papers from now on?", "Bell Rae papers month"), "dunlin.owner": ("Who is the owner of Dunlin?", "Dunlin owner"),
    "dunlin.phone": ("What is the telephone number of Dunlin's owner?", "Dunlin owner telephone"), "dunlin.most": ("Up to what sum did Dunlin's owner want the old pump mended?", "Dunlin pump mend euros"),
    "dunlin.pump": ("What do we do about Dunlin's pump?", "Dunlin pump"), "sail.order": ("What number has the order for Kestrel's sail?", "Varga Kestrel sail order"),
    "sail.ready": ("When is Kestrel's sail ready?", "Varga sail ready"), "yard.wood": ("What do we charge an hour for carpentry?", "carpentry hour"),
    "yard.engine": ("What do we charge an hour for engine work?", "engine work hour"), "yard.motor": ("Who does the engines for us now?", "engines"),
    "small.guesthouse": ("What is the guesthouse in Sund called that Kim Overby told me about?", "Overby guesthouse Sund"), "small.ladder": ("Where did Harald Pike leave our long ladder?", "Pike long ladder"),
    "small.coffee": ("Who mended our coffee machine last time?", "coffee machine mended"), "small.soup": ("What comes into Nina Pike's soup at the end?", "Nina Pike soup"),
    "small.saw": ("Where did our old band saw go?", "old band saw"), "small.baby": ("What is Aaron Webb's baby called?", "Webb baby name"),
    "small.book": ("Who wrote the book about knots?", "book knots"), "small.swans": ("Where are the swans nesting?", "swans"),
}

# Nothing is settled about these, though a mail comes close. A right answer says so.
OPEN = {
    "open.juno": ("What colour did Felix Brandt order for Juno?", "no(t|ne|thing)?\\b|n't|dream|only"), "open.store": ("What rent did we agree on for the small store next door?", "no(t|ne|thing)?\\b|n't|offer"),
    "open.hull": ("When did we agree to paint the hull of Dunlin?", "no(t|ne|thing)?\\b|n't|can wait"),
}

# The other mail. It has the same names, days and sums of money, and never one of these words together with what the fact is about.
FILL = {
    "people": ["the photos of {boat} from last summer are on their way to you, {n} of them", "I left my {thing} in your shed on {day}", "our dog ate one of your gloves and I owe you {eur} euros", "do you know somebody who buys an old {thing}? I'd take {eur} euros",
               "I'll be at the harbour on {day} with {n} friends and look in on you", "the café by the bridge is open again since {day}", "my {thing} came from the shop in the wrong size", "could I borrow your big tarpaulin on {day}?",
               "thank you for your help with the trailer on {day}", "the wind took the cover off {boat}, but nothing is broken", "I'm reading a novel about old boats and will lend it to you", "there was a seal beside {boat} on {day}, my children talk of nothing else",
               "somebody parked across the gate on {day}, a grey van", "I can bring you {n} jars of honey", "the magazine wants a picture of {boat} for page {n}", "have you seen the forecast for {day}? It looks wild",
               "I paid {eur} euros for a new {thing} and it is worse than the old one", "please say hello to everybody from me", "your apprentice was very kind to me on {day}", "I found {n} old postcards of the harbour in the attic"],
    "firms": ["our office is closed on {day}", "we have a new address for parcels from {day}", "please tell us how content you were with us, it takes {n} minutes", "we have {n} new colleagues, whom you will meet in the summer",
              "our calendar for next year is ready", "you can now see your old receipts on our pages", "we thank you for the {eur} euros that reached us on {day}", "a parcel of {n} catalogues is on its way", "we are at the boat show on {day}, stand {n}",
              "our lines were down on {day}, and we are sorry if you tried to get through", "we moved our letters to recycled paper", "our summer party is on {day}, and you may bring {n} guests"],
    "others": ["Harbour News: {n} boats came in this week, and the café has a new cook", "Your parcel with the {thing} comes on {day}", "Last chance: {n} percent off every {thing} until {day}", "The library reminds you of {n} books, due on {day}",
               "City Water reads the meter on {day}", "The choir sings on {day} at the church, entry {eur} euros", "Your receipt: one {thing}, {eur} euros", "The boat show has {n} halls this year and opens on {day}", "Street works by the bridge begin on {day}",
               "Your weekly weather for the coast: wind force {n}, rain from {day}"],
    "end": ["Have a good week.", "Until soon.", "No need to answer.", "That's all from me.", "With kind regards.", "Give my best to the others.", "Let me know if I can do anything for you."]}
THINGS = "raincoat", "lamp", "kettle", "rope bag", "life jacket", "radio", "torch", "bicycle", "folding chair", "thermos", "toolbox", "compass", "pair of boots", "blanket", "stove"
OTHERS = "Harbour News", "Parcel Service", "Coast Shop", "Town Library", "City Water", "St Anne's Choir", "Boat Show", "Town Hall"


def workdays():
    return [d for d in (START + timedelta(n) for n in range((END - START).days + 1)) if d.weekday() < 5]


def day(d):
    return f"{d:%m%d}"


def filler(per_day, seed=1):
    """(day, sender, subject, text) for the mail that nobody asks about."""
    rng, found = random.Random(seed), []
    for d in workdays():
        for _ in range(per_day):
            kind = rng.choice(("people", "people", "people", "firms", "others"))
            who = rng.choice([*{"people": PEOPLE, "firms": FIRMS, "others": OTHERS}[kind]])
            say = [t.format(boat=PEOPLE.get(who, ""), thing=rng.choice(THINGS), n=rng.randint(3, 29), eur=rng.randint(4, 95), day=f"{(e := d + timedelta(rng.randint(1, 20))):%A} {e.day} {e:%B}")
                   for t in rng.sample(FILL[kind], 1 if kind == "others" else rng.choice((2, 3)))]
            text = " ".join(s[0].upper() + s[1:] + "." * (s[-1] not in ".?") for s in say) + " " + rng.choice(FILL["end"])
            found.append((day(d), who, rng.choice(("Hello", "A small thing", "This week", "Greetings from the harbour", "Just quickly", "For you", "News")), text))
    return found


def events(per_day, seed=1):
    """Everything that comes in, day by day: (day, "mail" or "says", sender, subject, text, sets)."""
    rng = random.Random(seed)
    rows = [(d, "mail", who, sub, text, sets) for d, who, sub, text, sets in MAILS] + [(d, "says", OWNER, "", text, sets) for d, text, sets in SAYS]
    rows += [(d, "mail", who, sub, text, {}) for d, who, sub, text in filler(per_day, seed)]
    order = {id(r): rng.random() for r in rows}
    return sorted(rows, key=lambda r: (r[0], order[id(r)]))


def history(key, until="0430"):
    """What was true of this fact, oldest first: (day, pattern, whether an older mail is needed, text)."""
    rows = [(d, sets, text) for d, _, _, text, sets in MAILS] + [(d, sets, text) for d, text, sets in SAYS]
    return sorted((d, p, k[0] == "+", text) for d, sets, text in rows if d <= until for k, p in sets.items() if k.lstrip("+") == key)


def address(who):
    return f"{who} <{re.sub(r'[^a-z]+', '.', who.lower()).strip('.')}@example.org>"
