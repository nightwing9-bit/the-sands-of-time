using ShelfReservations.Domain;

var log = new ShelfLog("shelf-A1").Start();
log.Append(new AddStock(10));
log.Append(new Reserve("cust-1", 4));
Console.WriteLine($"{log.ShelfId}: onHand={log.Current.OnHand} reserved={log.Current.Reserved} available={log.Current.Available}");
