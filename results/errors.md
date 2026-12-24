# Sample of wrong answers

40 of the 164 answers that passed every check but do not match FinQA, picked by a hash of
the question id. The categories are judgement calls:

- **label**: the recorded answer does not fit the question, e.g. a dollar amount for a percentage
- **unit**: same calculation, different scale, e.g. thousands or a fraction instead of points
- **figure**: a different figure or reading of the question; some of these are model mistakes
- **sign**: same size, opposite sign

| Id | Question | Generated program | FinQA program | Category |
|---|---|---|---|---|
| K/2006/page_52.pdf-3 | by what percent did net cash from operations increase between 2004 and 2006? | `subtract(1410.5, 1229.0), divide(#0, 1229.0)` | `subtract(1410.5, 1229.0), subtract(#0, 1229.0)` | label |
| MKTX/2012/page_42.pdf-1 | by how much did the high of mktx stock increase from 2011 to march 2012? | `subtract(37.79, 24.19)` | `subtract(37.79, 31.16), divide(#0, 31.16)` | figure |
| DG/2009/page_77.pdf-1 | what is the yearly depreciation rate for land improvements? | `divide(const_1, 20)` | `divide(const_100, 20)` | unit |
| PPG/2018/page_85.pdf-1 | are the 2018 environmental reserves greater than asbestos-related claim reserves? | `greater(291, 180)` | `add(180, 291)` | label |
| DVN/2018/page_35.pdf-4 | what was the tax rate on the net earnings due to the gain on the sale of our aggregate ownership interests in enlink discontinued operations | `subtract(2.6, 2.2), divide(#0, 2.6)` | `subtract(2.6, 2.2), divide(#0, 2.2)` | figure |
| FIS/2016/page_31.pdf-4 | what is the total return if $ 100000 are invested in fidelity national information system in 12/11 and sold in 12/16? | `subtract(311.81, const_100), divide(#0, const_100)` | `subtract(311.81, const_100), divide(const_1000000, const_100), multiply(#1, #0)` | unit |
| MSI/2008/page_69.pdf-2 | what was the percentage decline in the operating loss from 2007 to 2008 | `subtract(-2199, -1201), divide(#0, -1201)` | `subtract(1.2, 2.2), divide(#0, 1.2)` | sign |
| EL/2008/page_59.pdf-1 | considering the expected return rate on assets , what is the total value of plan assets in 2008 , in millions? | `divide(47.0, 7.75%)` | `multiply(1.7, const_100), divide(#0, 7.75)` | figure |
| STT/2009/page_25.pdf-2 | what was the percent change in the aggregate net asset values of the collateral pools underlying ssga lending funds between 2008 and 2009? | `subtract(24, 31), divide(#0, 31)` | `subtract(31, 24), divide(#0, 24)` | label |
| ETR/2004/page_239.pdf-4 | what is the increase in operation and maintenance expenses as a percentage of net revenue in 2003? | `add(7.1, 4.4), divide(#0, 426.6)` | `add(6.6, 3.7), divide(#0, 426.6)` | figure |
| STT/2007/page_111.pdf-4 | what is the percent change in indemnified securities financing between 2006 and 2007? | `subtract(558368, 506032), divide(#0, 506032)` | `subtract(558368, 506032)` | label |
| SNA/2012/page_110.pdf-1 | in 2012 what was the percent change in the number of shares that was not vested | `subtract(509, 707), divide(#0, 707)` | `subtract(509, 707), subtract(#0, 707)` | label |
| IP/2006/page_38.pdf-3 | what was the percentage of total debt associated with lease obligations related to discontinued operations and businesses held for sale due in 2007 | `divide(23, 692)` | `divide(23, 2329)` | figure |
| SNA/2007/page_49.pdf-1 | what was the average cash flow provided from operating activities from 2005 to to 2007 $ 231.1 million in 2007 , $ 203.4 million in 2006 , and $ 221.1 million in 2005 . | `add(231.1, 203.4), add(#0, 221.1), divide(#1, const_3)` | `add(231.1, 203.4), add(203.4, #0), add(#1, const_3)` | label |
| AMT/2014/page_149.pdf-2 | what would 2014 contingent consideration be without the foreign currency translation adjustment , in millions? | `add(28524, 4934), divide(#0, const_1000)` | `add(4934, 28524)` | unit |
| INTC/2013/page_31.pdf-4 | what was the percent of the increase in the dow jones u.s . technology index from 2011 to 2012 | `subtract(209, 191), divide(#0, 191)` | `divide(209, 191), divide(#0, 191)` | label |
| AMT/2012/page_118.pdf-2 | pursuant to the agreement , on march 30 , 2012 , what was the approximate price for each site the company purchased in thousands | `multiply(151.7, const_1000), divide(#0, 800)` | `divide(151.7, 800)` | unit |
| CME/2010/page_69.pdf-3 | what is the annual interest expense on the fixed rate notes due march 2018 after the hedge transaction? | `multiply(612.5, 4.46%)` | `multiply(612.5, const_1000000), multiply(#0, 4.72%)` | figure |
| AOS/2010/page_18.pdf-2 | what was the difference in the cumulative total return for a o smith corp and the russell 1000 index for the five year period ended 12/31/10? | `subtract(178.8, 113.6)` | `subtract(178.8, const_100), divide(#0, const_100), subtract(113.6, const_100), divide(#2, const_100), subtract(#1, #3)` | unit |
| AES/2001/page_85.pdf-2 | prior to the first remarketing date , what is the annual interest cost on the remarketable or redeemable securities ( 2018 2018roars 2019 2019 ) ? | `multiply(200, 7.375%)` | `multiply(200, const_1000000), multiply(#0, 7.375%)` | unit |
| GS/2018/page_69.pdf-2 | what was net interest income in the consolidated statements of earnings in billions for 2016? | `add(const_1, 13%), divide(2.93, #0)` | `subtract(const_100, 13), divide(#0, const_100), multiply(#1, 2.93)` | figure |
| AMT/2007/page_29.pdf-2 | what portion of the woburn property owned by the american tower corporation is subleased? | `subtract(163000, 57100), divide(#0, 163000)` | `divide(163000, 57800), divide(#0, 163000)` | label |
| SNA/2007/page_69.pdf-3 | what was the percentage change in the minority interest from 2005 to 2006 | `subtract(-3.7, -3.5), divide(#0, -3.5)` | `multiply(4.9, const_m1), subtract(#0, -3.7), divide(#0, 3.7)` | figure |
| BLL/2006/page_67.pdf-1 | current assets were what percent of net assets acquired for the can and alcan transactions? | `divide(259.5, 802.6)` | `add(259.5, 0.2)` | label |
| AOS/2010/page_18.pdf-1 | what was the difference in the cumulative total return for a o smith corp and the s&p small cap 600 index for the five year period ended 12/31/10? | `subtract(178.8, 123.8)` | `subtract(178.8, const_100), divide(#0, const_100), subtract(123.8, const_100), divide(#2, const_100), subtract(#1, #3)` | unit |
| WRK/2018/page_107.pdf-4 | what percent would the balance by the end of 2018 increase if the unrecognized tax benefits were included? | `add(127.1, 70.4), subtract(#0, 127.1), divide(#1, 127.1)` | `add(108.7, 138.0), add(#0, 127.1), subtract(#1, 127.1), divide(#2, 127.1)` | figure |
| AAPL/2006/page_100.pdf-2 | what was the 2005 tax expense? | `multiply(480, const_1)` | `multiply(480, 27%)` | figure |
| ETR/2016/page_150.pdf-4 | what are the payments for the next three years on the entergy new orleans storm recovery bonds ( in millions? ) | `add(10.6, 11), add(#0, 11.2)` | `add(10.6, 11)` | label |
| IP/2009/page_84.pdf-3 | at december 31 , 2009 , total future minimum commitments under existing non-cancelable leases and purchase obligations what was the percent of the lease obligations compared to the purchase obligations in 2012 | `divide(124, 623)` | `divide(124, 747)` | figure |
| UNP/2011/page_33.pdf-1 | with a similar improvement as in 2010 , what would expected operating ratio be in 2011? | `subtract(70.6%, 5.5%)` | `divide(5.5, const_100), add(#0, 70.6%)` | label |
| AMAT/2013/page_37.pdf-1 | what is the total return if 100000 are invested in applied materials in 2008 and sold in 2011? | `subtract(118.21, const_100), divide(#0, const_100)` | `divide(100000, const_100), subtract(118.21, const_100), multiply(#0, #1)` | unit |
| GIS/2019/page_68.pdf-1 | what is the sales growth rate from 2017 to 2018? | `subtract(17057.4, 16772.9), divide(#0, 16772.9)` | `subtract(17057.4, 16772.9)` | label |
| HWM/2015/page_173.pdf-1 | how bigger were the interest and penalties concerning the interest income in the year 2015? | `subtract(8, 2)` | `divide(8, 2), subtract(#0, 1)` | figure |
| JPM/2008/page_87.pdf-2 | what is the minimum capital requirement as defined by the net capital rule in millions | `subtract(4.7, 3.3), multiply(#0, const_1000)` | `subtract(4.7, 3.3)` | unit |
| GPN/2013/page_92.pdf-2 | what is the percentage change in the expected minimum payments from 2014 to 2015? | `subtract(8985, 11057), divide(#0, 11057)` | `subtract(8985, 11057)` | label |
| MRO/2013/page_19.pdf-1 | what was total acres expiring in millions for other africa? | `add(189, 2605), add(#0, 189), divide(#1, const_1000)` | `table_sum(other africa, none)` | unit |
| MRO/2013/page_19.pdf-3 | what was average worldwide net acreage expiring in the total three year period , in millions? | `table_average(worldwide, none), divide(#0, const_1000)` | `table_sum(worldwide, none)` | label |
| UNP/2007/page_25.pdf-3 | what was change in millions of free cash flow from 2005 to 2007? | `subtract(487, 234)` | `subtract(487, 516)` | figure |
| JPM/2018/page_90.pdf-6 | in 2017 what was the percent of the cib markets net interest income as part of the managed interest income | `divide(4630, 51410)` | `divide(4630, 46780)` | figure |
| SNA/2007/page_49.pdf-4 | what was the percentage change in the cash dividends paid per common share from 2006 to 2007 | `subtract(1.11, 1.08), divide(#0, 1.08)` | `add(1.11, 1.08), divide(#0, 1.08)` | label |
