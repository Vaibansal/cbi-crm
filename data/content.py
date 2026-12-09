"""Names, conversation topics and customer quotes used by generate.py. All fictional."""

FIRST = """Aarohi Aarav Abhay Aditi Advait Ajay Akash Alka Amrita Ananya Aniket Anjali Aparna Arindam Arun Ashwin Avni
Bhavna Bharat Charu Chetan Deepa Devika Dhruv Dinesh Divya Ekta Esha Farhan Fatima Gagan Gauri Girish Harleen Hema Ira
Ishaan Jaya Jasmine Jatin Joseph Jyoti Kabir Kajal Kamal Karthik Kiran Lakshmi Lalit Madhav Madhuri Malini Manav Maria
Meera Mihir Mohit Mukesh Nandini Naveen Neel Niharika Nisha Noor Omkar Pallavi Parth Pranav Preeti Rahul Rajesh Rehana
Revathi Rhea Rishi Riya Rukmini Sahil Salma Sameera Sandeep Sanjana Satish Shruti Siddharth Simran Sneha Sudha Tanvi Tara
Tejas Uday Uma Varun Ved Vidya Vinod Yamini Yash Zoya""".split()

LAST = """Acharya Agarwal Ahuja Anand Banerjee Bedi Bhatt Bhattacharya Borkar Chacko Chatterjee Chauhan Chopra Dalal Das
Deshmukh Dhar Dixit Dsouza Dutta Fernandes Gaikwad George Ghosh Gill Goyal Gupta Hazarika Hegde Hussain Iyengar Jacob Jain
Jha Joshi Kamath Kapoor Kaul Khan Khanna Kohli Krishnan Kulkarni Lobo Mahajan Mathew Mehra Menon Mishra Mukherjee Naidu
Nair Narayan Pai Pandey Patel Patil Pillai Pradhan Qureshi Raman Rana Rastogi Reddy Saha Saini Sarma Sen Sequeira Shah
Shetty Singh Sinha Subramaniam Syed Thakur Tiwari Trivedi Varghese Varma Vyas Yadav""".split()

BUSINESS_FIRST = """Kesar Nilgiri Saffron Banyan Monsoon Copperleaf Sandalwood Riverstone Marigold Peepal Indigo Lotus
Silverline Tamarind Malabar Deccan Konkan Himgiri Suvarna Ashoka Chandan Gulmohar Rajhans Neem Mayura Sagar Aravalli
Vindhya Kaveri Narmada Shikhar Utsav Pragati Navrang Triveni Amber Jasmine Coral Palash Kadamba""".split()
BUSINESS_LAST = """Textiles Foods Interiors Packaging Ceramics Logistics Diagnostics Studios Hardware Electricals Pharma
Furnishings Exports Printers Bakers Motors Stationers Opticals Nurseries Catering Engineering Travels Jewels Organics
Footwear Plastics Tiles Garments Instruments Kitchens""".split()
EMPLOYER_LAST = """Software Hospitals Industries Retail Consulting Aviation Insurance Energy Media Infrastructure
Laboratories Telecom Automotive Education Shipping""".split()

# (who, youngest, oldest, life context?, what happened, what came up next time, Hinglish one-liner)
# None of these may suggest that the customer wants to borrow, or wants a deposit.
TOPICS = [
    ("any", 25, 70, True, "Asked about using the debit card in Japan, as the family flies to Tokyo for cherry blossom season", "Back from Japan, the card worked everywhere except one small ramen shop", "Japan trip se pehle card ka international use samajhna tha."),
    ("any", 25, 70, True, "Off to Coorg for a long weekend and wanted the nearest ATM list", "Loved Coorg, came back with far too much coffee and left a packet at the branch", "Coorg jaane se pehle wahan ke ATM ki list maangi."),
    ("any", 30, 50, True, "Daughter has moved to a new school and the morning bus is at 6:50, so no calls before 10", "Daughter has settled in and made the school quiz team", "Beti ka naya school hai, subah 10 ke baad hi call karein."),
    ("any", 30, 52, True, "Son has class 10 board exams, so the house is on silent mode and calls should wait until evening", "Board exams are over and the son has picked science", "Bete ke board exams chal rahe hain, shaam ko hi phone karein."),
    ("any", 54, 70, True, "Thinking aloud about retirement, wants to teach maths to neighbourhood children", "Has started the weekend maths class with six students", "Retirement ke baad bachchon ko maths padhana chahte hain."),
    ("any", 54, 70, True, "Has bought a telescope and is planning to spend more time at the family farm near Nashik", "Saw Saturn's rings from the farm and sent the branch a photo print", "Nashik wale farm par zyada samay bitana chahte hain."),
    ("salaried", 23, 58, True, "Has started a new job and needed the salary account details letter for HR", "Settled into the new job, likes the team, dislikes the commute", "Nayi job join ki hai, HR ke liye account letter chahiye tha."),
    ("salaried", 23, 58, True, "Promoted to regional head and will travel three days a week, so prefers messages to calls", "Travel has eased and Tuesdays are now the best day to talk", "Promotion ke baad travel badh gaya hai, message karna behtar hai."),
    ("salaried", 23, 58, True, "Company moved its office to another part of the city and the home branch is now out of the way", "Now visits the branch near the new office and finds it quicker", "Office shift ho gaya hai, ab doosri branch paas padti hai."),
    ("owner", 28, 70, True, "Celebrating ten years of the business with a small staff lunch and invited the RM", "The anniversary lunch went well, forty people came", "Business ke das saal poore hue, staff ke saath lunch rakha hai."),
    ("owner", 28, 70, True, "Won a local trade award and is proud that the staff nominated the firm", "The award has brought two new clients from Pune", "Trade award mila hai, staff ne hi nominate kiya tha."),
    ("owner", 28, 70, True, "Eldest child has joined the business and is learning the accounts side", "The child has moved all the paper registers to a computer", "Bada beta ab business mein haath bata raha hai."),
    ("any", 23, 70, True, "Training for a half marathon and laughed that banking errands count as cardio", "Finished the half marathon in under two and a half hours", "Half marathon ki training chal rahi hai."),
    ("any", 23, 70, True, "Has adopted a street puppy called Biscuit, who barked through the whole call", "Biscuit has grown, and now sleeps through calls", "Ghar mein naya puppy aaya hai, naam Biscuit rakha hai."),
    ("any", 30, 70, True, "Mother is staying for two months and needs a branch with a ramp when she visits", "Mother visited the branch, the ramp was fine and she liked the tea", "Maa saath reh rahi hain, unke liye ramp wali branch chahiye."),
    ("any", 23, 70, True, "Learning the violin after twenty years and practises at 7 pm, so calls should come earlier", "Played one full song for the family without stopping", "Violin seekh rahe hain, shaam 7 baje phone na karein."),
    ("any", 23, 70, True, "Volunteers at a library on Saturdays and asked if the branch had old magazines to donate", "The library was pleased with the two boxes of magazines", "Shanivaar ko library mein volunteer karte hain."),
    ("any", 23, 70, True, "Wants all contact in the evening after 6, on the phone and never by email", "Thanked the RM for sticking to evening calls", "Shaam 6 ke baad hi call karein, email nahi."),
    ("any", 23, 70, True, "Prefers Hindi for calls and English for anything written", "Happy that the last letter came in English as asked", "Baat Hindi mein, likha hua English mein chahiye."),
    ("any", 23, 70, True, "Following the cricket series closely and asked not to be called during matches", "India won the series and the customer was in a very good mood", "Match ke time call na karein, cricket ke bade fan hain."),
    ("any", 23, 70, True, "Cooking for twenty people for Onam and joked that the bank should send helpers", "The Onam lunch was a success, with leftovers for three days", "Tyohaar par bees logon ka khana bana rahe hain."),
    ("any", 23, 70, True, "Growing tomatoes on the balcony and gave the RM long advice on compost", "The tomatoes did well until the pigeons found them", "Balcony mein tamatar uga rahe hain."),
    ("any", 23, 70, False, "Complained that a replacement debit card was nine days late; it was traced to the courier", "New card arrived, and the customer appreciated the follow-up call", "Debit card nau din late aaya, courier ki galti thi."),
    ("any", 23, 70, False, "Complained about a long queue at the branch on a Monday; the RM suggested booking a slot", "Booked a slot this time and was out in ten minutes", "Monday ko branch mein lambi line thi, shikayat ki."),
    ("any", 23, 70, False, "Was charged twice for a restaurant bill and wanted one entry reversed", "The duplicate restaurant charge was reversed within the week", "Restaurant ka bill do baar kat gaya tha."),
    ("any", 23, 70, False, "The app logged out on every update; reinstalling it solved the problem", "No more app trouble, and the fingerprint login is a favourite", "App baar baar logout ho raha tha, reinstall se theek hua."),
    ("any", 23, 70, False, "Name was misspelt on the cheque book and a corrected one was ordered", "The corrected cheque book arrived with the right spelling", "Cheque book par naam galat chhapa tha."),
    ("any", 23, 70, False, "Moved within the city earlier in the year and updated the mailing address", "Confirmed that letters now reach the new address", "Ghar ka address update karwaya."),
    ("any", 23, 70, False, "Could not find the yearly statement for the accountant and was shown where to download it", "Downloaded the statement without help this time", "Accountant ke liye saal ka statement chahiye tha."),
    ("any", 23, 70, False, "Received a suspicious call claiming to be from the bank, shared nothing and reported it", "Told the whole housing society about the scam call", "Fake bank call aaya tha, kuch share nahi kiya."),
    ("any", 23, 70, False, "Wanted to add a nominee and asked which form to bring", "Nominee details are now complete", "Nominee add karne ka form poocha."),
    ("any", 23, 70, False, "Contactless payment stopped working at the metro gate; the setting had been switched off", "Contactless works again and mornings are faster", "Metro par contactless card kaam nahi kar raha tha."),
    ("any", 23, 70, False, "Locker visit timing clashed with work, so a Saturday slot was found", "The Saturday locker visit went smoothly", "Locker ke liye Saturday ka slot chahiye tha."),
    ("any", 23, 70, False, "Changed phone and needed help registering the app on the new one", "The new phone is set up, and the old one went to a nephew", "Naye phone par app register karna tha."),
    ("any", 23, 70, False, "Too many SMS alerts at night; small-value alerts were turned off", "Sleeping better without the midnight alerts", "Raat ko bahut SMS alerts aate the, band karwaye."),
    ("any", 23, 70, False, "Found the app text too small and was shown the display setting", "Has shown two neighbours how to enlarge the app text", "App ka text chhota lag raha tha, setting dikhayi."),
    ("any", 23, 70, False, "Signature had changed over the years and a cheque was returned; specimen updated at the branch", "Cheques are clearing normally with the new signature", "Signature badal gaya tha, branch mein update kiya."),
    ("any", 23, 70, False, "Asked which weekday is quietest at the branch", "Wednesday mornings turned out to be quiet, as advised", "Branch mein bheed kis din kam rehti hai, poocha."),
    ("any", 23, 70, False, "Needed an account confirmation letter for a visa application", "Visa came through and the letter was accepted the first time", "Visa ke liye bank letter chahiye tha."),
    ("any", 23, 70, False, "Electricity bill autopay failed once; it was set up again", "Autopay has worked every month since", "Bijli bill ka autopay fail hua tha."),
    ("any", 23, 70, False, "Asked to receive statements by email instead of on paper", "Email statements are arriving, with less clutter at home", "Paper ki jagah email statement chahiye."),
    ("any", 23, 70, False, "Left an umbrella at the branch and asked the RM to keep it aside", "Collected the umbrella on the first day of rain", "Branch mein chhata bhool gaye the."),
]

OPENERS = {"en": ["", "Short call. ", "At the branch. ", "Quick catch-up. ", "Customer called. ", "Brief chat. "],
           "hinglish": ["", "Chhoti si call. ", "Branch par mile. ", "Customer ka phone aaya. ", "Thodi der baat hui. "]}
CLOSERS = {"en": ["", " Nothing further needed.", " All sorted on the spot.", " Was in good spirits.", " In a hurry, so kept it short.", " Thanked the team.", " Will visit again next month."],
           "hinglish": ["", " Aur kuch nahi chahiye.", " Wahin par kaam ho gaya.", " Khush the.", " Jaldi mein the.", " Team ko thanks bola.", " Agle mahine phir aayenge."]}

# What a customer holds at other institutions. The names are made up, like everything here.
INSTITUTIONS = {
    "credit_card": ["Harbor Bank", "Metro Savings Bank", "Zenith Bank", "Crestline Bank"],
    "fixed_deposit": ["Harbor Bank", "Metro Savings Bank", "Zenith Bank", "Unity Small Finance Bank"],
    "mutual_fund": ["Orion Mutual Fund", "Lumen Asset Management", "Peak Funds"],
    "life_insurance": ["Shield Life", "Anchor Assurance", "Evergreen Life"],
    "health_insurance": ["Careway Health", "Evergreen Health", "Anchor Health"],
}
HOLDING_WORDS = {"credit_card": "a credit card", "fixed_deposit": "a fixed deposit", "mutual_fund": "a mutual fund",
                 "life_insurance": "a life policy", "health_insurance": "a health policy"}
