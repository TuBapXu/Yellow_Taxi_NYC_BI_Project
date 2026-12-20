-- Kiểm thử tính duy nhất của cặp Lineage (SourceFileID, SourceRowNumber) trên Fact v1.3
select
    "SourceFileID",
    "SourceRowNumber",
    count(*) as duplicate_count
from {{ ref('FactTaxiTrip') }}
group by "SourceFileID", "SourceRowNumber"
having count(*) > 1
